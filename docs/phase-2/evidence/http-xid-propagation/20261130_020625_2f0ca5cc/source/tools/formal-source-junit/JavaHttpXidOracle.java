import com.fasterxml.jackson.databind.ObjectMapper;
import com.sun.net.httpserver.HttpExchange;
import com.sun.net.httpserver.HttpServer;
import java.lang.reflect.Proxy;
import java.net.InetSocketAddress;
import java.net.URI;
import java.net.http.HttpClient;
import java.net.http.HttpRequest;
import java.net.http.HttpResponse;
import java.nio.charset.StandardCharsets;
import java.nio.file.Files;
import java.nio.file.Path;
import java.time.Duration;
import java.util.ArrayList;
import java.util.LinkedHashMap;
import java.util.List;
import java.util.Map;
import java.util.Objects;
import java.util.concurrent.Executors;
import javax.servlet.http.HttpServletRequest;
import org.apache.seata.core.context.RootContext;
import org.apache.seata.integration.http.TransactionPropagationInterceptor;

/** 实际 JDK HTTP 双向夹具；Servlet 桥仅提供原请求头，事务绑定及清理由原 Seata 拦截器执行。 */
public final class JavaHttpXidOracle {
    private static final ObjectMapper JSON = new ObjectMapper();
    private static final List<Map<String, Object>> EVENTS = new ArrayList<>();

    /** 参数为独占工作目录；实际监听仅回环，stop 文件或期限使自有服务器退出。 */
    public static void main(String[] args) throws Exception {
        Path work = Path.of(args[0]);
        HttpServer server = HttpServer.create(new InetSocketAddress("127.0.0.1", 0), 8);
        var executor = Executors.newSingleThreadExecutor();
        server.setExecutor(executor);
        server.createContext("/roundtrip/", JavaHttpXidOracle::handle);
        server.start();
        Files.writeString(work.resolve("ready"), Integer.toString(server.getAddress().getPort()));
        try {
            long deadline = System.nanoTime() + Duration.ofSeconds(120).toNanos();
            while (!Files.exists(work.resolve("stop"))) {
                if (System.nanoTime() >= deadline) { throw new IllegalStateException("Owned oracle deadline"); }
                Thread.sleep(20);
            }
        } finally {
            server.stop(0); executor.shutdown();
            JSON.writeValue(work.resolve("java-events.json").toFile(), EVENTS);
        }
    }

    private static void handle(HttpExchange exchange) {
        Map<String, Object> event = new LinkedHashMap<>();
        event.put("pid", ProcessHandle.current().pid());
        event.put("before", RootContext.getXID());
        event.put("peer", exchange.getRemoteAddress().toString());
        HttpServletRequest request = (HttpServletRequest) Proxy.newProxyInstance(
                JavaHttpXidOracle.class.getClassLoader(), new Class<?>[] {HttpServletRequest.class},
                (proxy, method, args) -> {
                    if ("getHeader".equals(method.getName())) {
                        return exchange.getRequestHeaders().getFirst((String) args[0]);
                    }
                    throw new UnsupportedOperationException(method.getName());
                });
        TransactionPropagationInterceptor interceptor = new TransactionPropagationInterceptor();
        try {
            if (Objects.nonNull(RootContext.getXID())) { throw new IllegalStateException("Prior request leaked"); }
            if (!interceptor.preHandle(request, null, null)) { throw new IllegalStateException("Original interceptor refused"); }
            String xid = RootContext.getXID();
            event.put("incoming", exchange.getRequestHeaders().getFirst(RootContext.KEY_XID));
            event.put("bound", xid);
            int callbackPort = Integer.parseInt(exchange.getRequestURI().getPath().substring("/roundtrip/".length()));
            HttpRequest.Builder builder = HttpRequest.newBuilder(URI.create("http://127.0.0.1:" + callbackPort + "/participant"))
                    .timeout(Duration.ofSeconds(10));
            if (Objects.nonNull(xid)) { builder.setHeader(RootContext.KEY_XID, xid); }
            HttpClient client = HttpClient.newBuilder().connectTimeout(Duration.ofSeconds(10)).build();
            HttpResponse<String> response = client.send(builder.GET().build(), HttpResponse.BodyHandlers.ofString(StandardCharsets.UTF_8));
            if (response.statusCode() != 200) { throw new IllegalStateException("Rust callback refused"); }
            event.put("callback", response.body());
            byte[] body = ("java:" + (Objects.isNull(xid) ? "-" : xid) + "\n" + response.body()).getBytes(StandardCharsets.UTF_8);
            exchange.sendResponseHeaders(200, body.length); exchange.getResponseBody().write(body);
        } catch (Exception error) {
            event.put("error", error.toString());
            try { exchange.sendResponseHeaders(500, -1); } catch (Exception ignored) { event.put("write_failed", true); }
        } finally {
            try { interceptor.afterCompletion(request, null, null, null); }
            catch (Exception error) { event.put("cleanup_error", error.toString()); }
            event.put("after", RootContext.getXID());
            EVENTS.add(event); exchange.close();
        }
    }
}
