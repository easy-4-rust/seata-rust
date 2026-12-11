import java.io.DataInputStream;
import java.io.OutputStream;
import java.net.InetAddress;
import java.net.InetSocketAddress;
import java.net.ServerSocket;
import java.net.Socket;
import java.nio.file.Files;
import java.nio.file.Path;
import java.security.KeyFactory;
import java.security.KeyStore;
import java.security.cert.CertificateFactory;
import java.security.cert.X509Certificate;
import java.security.spec.PKCS8EncodedKeySpec;
import java.util.Objects;
import java.util.Set;
import java.util.concurrent.ConcurrentHashMap;
import java.util.concurrent.ExecutorService;
import java.util.concurrent.Executors;
import java.util.concurrent.Semaphore;
import java.util.concurrent.TimeUnit;
import java.util.concurrent.atomic.AtomicInteger;
import javax.net.ssl.KeyManagerFactory;
import javax.net.ssl.SSLContext;
import javax.net.ssl.SSLParameters;
import javax.net.ssl.SSLSocket;
import javax.net.ssl.TrustManagerFactory;

/** 自有回环到 TC 的 mTLS 字节透传，保留 SDK 原始帧；显式故障门仅扣留并丢弃首个二阶段响应帧，不代发或改写。 */
public final class JavaTcTlsResponseLossBridge implements AutoCloseable {
    private final ServerSocket listener;
    private final ExecutorService workers = Executors.newFixedThreadPool(9);
    private final Set<Socket> sockets = ConcurrentHashMap.newKeySet();
    private final Semaphore capacity = new Semaphore(4);
    private final AtomicInteger sequence = new AtomicInteger();
    private final AtomicInteger failures = new AtomicInteger();
    private volatile boolean stopping;
    private final Set<String> gated = ConcurrentHashMap.newKeySet();
    private final SSLContext tls;
    private final String host;
    private final int port;
    private final Path output;
    /** 参数为原 TC 地址、自有 DER 材料和证据目录；建立只监听回环的有界适配器。 */
    public JavaTcTlsResponseLossBridge(String host, int port, Path material, Path output) throws Exception {
        this.host = host; this.port = port; this.output = output;
        Files.createDirectories(output);
        Files.createDirectories(output.resolve("fault"));
        Files.createDirectories(output.resolve("delivered"));
        CertificateFactory certificates = CertificateFactory.getInstance("X.509");
        X509Certificate root = (X509Certificate) certificates.generateCertificate(Files.newInputStream(material.resolve("root.der")));
        X509Certificate client = (X509Certificate) certificates.generateCertificate(Files.newInputStream(material.resolve("client.der")));
        KeyStore trust = KeyStore.getInstance("PKCS12"); trust.load(null, null); trust.setCertificateEntry("root", root);
        KeyStore identity = KeyStore.getInstance("PKCS12"); identity.load(null, null);
        char[] password = "owned-bridge-fixture".toCharArray();
        identity.setKeyEntry("client", KeyFactory.getInstance("EC").generatePrivate(new PKCS8EncodedKeySpec(Files.readAllBytes(material.resolve("client.key.der")))), password, new java.security.cert.Certificate[] {client});
        KeyManagerFactory km = KeyManagerFactory.getInstance(KeyManagerFactory.getDefaultAlgorithm()); km.init(identity, password);
        TrustManagerFactory tm = TrustManagerFactory.getInstance(TrustManagerFactory.getDefaultAlgorithm()); tm.init(trust);
        tls = SSLContext.getInstance("TLSv1.3"); tls.init(km.getKeyManagers(), tm.getTrustManagers(), null);
        listener = new ServerSocket(); listener.bind(new InetSocketAddress(InetAddress.getLoopbackAddress(), 0));
        workers.submit(this::accept);
    }
    /** 无参数；返回原 SDK 应连接的自有回环地址。 */
    public String address() { return "127.0.0.1:" + listener.getLocalPort(); }
    private void accept() {
        while (!stopping) {
            try {
                Socket plain = listener.accept();
                if (!capacity.tryAcquire()) { plain.close(); continue; }
                sockets.add(plain); int connection = sequence.incrementAndGet();
                workers.submit(() -> connect(plain, connection));
            } catch (Exception error) { if (!stopping) failures.incrementAndGet(); }
        }
    }
    private void connect(Socket plain, int connection) {
        Socket transport = new Socket();
        try {
            transport.connect(new InetSocketAddress(host, port), 3000);
            SSLSocket secure = (SSLSocket) tls.getSocketFactory().createSocket(transport, "seata.example.test", port, true);
            sockets.add(secure); secure.setSoTimeout(5000);
            SSLParameters parameters = secure.getSSLParameters(); parameters.setEndpointIdentificationAlgorithm("HTTPS"); parameters.setProtocols(new String[] {"TLSv1.3"}); secure.setSSLParameters(parameters); secure.startHandshake();
            workers.submit(() -> forward(plain, secure, connection, "client"));
            forward(secure, plain, connection, "server");
            sockets.remove(secure); secure.close();
        } catch (Exception error) { if (!stopping) failures.incrementAndGet(); }
        finally { try { plain.close(); transport.close(); } catch (Exception ignored) { failures.incrementAndGet(); } sockets.remove(plain); capacity.release(); }
    }
    private void forward(Socket from, Socket to, int connection, String direction) {
        try {
            DataInputStream input = new DataInputStream(from.getInputStream()); OutputStream target = to.getOutputStream(); int index = 0;
            while (!stopping) {
                byte[] prefix = input.readNBytes(7); if (prefix.length == 0) break;
                if (prefix.length != 7) throw new IllegalStateException("truncated native header");
                int length = java.nio.ByteBuffer.wrap(prefix, 3, 4).getInt();
                if (length < 16 || length > 1048576) throw new IllegalStateException("invalid native length");
                byte[] tail = input.readNBytes(length - 7); if (tail.length != length - 7) throw new IllegalStateException("truncated native frame");
                byte[] frame = new byte[length]; System.arraycopy(prefix, 0, frame, 0, 7); System.arraycopy(tail, 0, frame, 7, tail.length);
                String name = connection + "-" + direction + "-" + (++index) + ".bin";
                Files.write(output.resolve(name), frame);
                if (holdResponse(frame, name, connection, direction, from, to)) return;
                target.write(frame); target.flush();
                Files.write(output.resolve("delivered").resolve(name), frame);
            }
        } catch (Exception error) { if (!stopping && !from.isClosed() && !to.isClosed()) failures.incrementAndGet(); }
        finally { try { from.close(); to.close(); } catch (Exception ignored) { failures.incrementAndGet(); } }
    }
    private boolean holdResponse(byte[] frame, String name, int connection, String direction, Socket from, Socket to) throws Exception {
        if (!"client".equals(direction) || frame[9] != 1) return false;
        int header = Short.toUnsignedInt(java.nio.ByteBuffer.wrap(frame, 7, 2).getShort());
        if (header < 16 || header + 2 > frame.length) return false;
        int kind = Short.toUnsignedInt(java.nio.ByteBuffer.wrap(frame, header, 2).getShort());
        String decision = kind == 4 ? "commit" : kind == 6 ? "rollback" : null;
        Path control = output.resolve("fault");
        if (Objects.isNull(decision) || !Files.exists(control.resolve(decision + ".arm")) || !gated.add(decision)) return false;
        int request = java.nio.ByteBuffer.wrap(frame, 12, 4).getInt();
        String identity = "\"frame\":\"" + name + "\",\"connection\":" + connection + ",\"request_id\":" + request + ",\"kind\":" + kind;
        Path temporary = control.resolve(decision + "-hit.tmp");
        Files.writeString(temporary, "{" + identity + ",\"action\":\"response-held-before-write\"}");
        Files.move(temporary, control.resolve(decision + "-hit.json"), java.nio.file.StandardCopyOption.ATOMIC_MOVE);
        long deadline = System.nanoTime() + TimeUnit.SECONDS.toNanos(15);
        while (!stopping && !from.isClosed() && !to.isClosed() && !Files.exists(control.resolve(decision + ".abort"))) {
            if (System.nanoTime() >= deadline) throw new IllegalStateException("owned fault gate deadline exceeded");
            Thread.sleep(20);
        }
        Files.writeString(control.resolve(decision + "-aborted.json"), "{" + identity + ",\"action\":\"dropped-without-write\"}");
        return true;
    }
    /** 关闭所有自有 socket 并排空线程；不发送事务补偿或改写任何原生帧。 */
    @Override public void close() throws Exception {
        stopping = true; listener.close(); for (Socket socket : sockets) socket.close(); workers.shutdown();
        if (!workers.awaitTermination(6, TimeUnit.SECONDS)) { workers.shutdownNow(); throw new IllegalStateException("bridge drain exceeded"); }
        if (sequence.get() == 0) throw new IllegalStateException("no original SDK connection");
        Files.writeString(output.resolve("bridge.txt"), "connections=" + sequence.get() + "\ntransport_observations=" + failures.get() + "\nfield_translation=false\n");
    }
}
