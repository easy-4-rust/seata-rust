import com.mysql.cj.NativeSession;
import com.mysql.cj.jdbc.JdbcConnection;
import java.net.Socket;
import java.security.MessageDigest;
import java.security.cert.CertificateException;
import java.sql.Connection;
import java.sql.DriverManager;
import java.sql.ResultSet;
import java.sql.SQLException;
import java.sql.Statement;
import java.util.Objects;
import javax.net.ssl.SSLHandshakeException;
import javax.net.ssl.SSLSession;
import javax.net.ssl.SSLSocket;

/** 固定原 JDBC 驱动的新连接证书观察器，只读取物理身份和实际 TLS 会话。 */
public final class XaCertificateJdbcProbe {
    private XaCertificateJdbcProbe() { }

    private static String quote(String value) {
        return "\"" + Objects.requireNonNull(value).replace("\\", "\\\\")
                .replace("\"", "\\\"").replace("\r", "\\r").replace("\n", "\\n")
                .replace("\t", "\\t") + "\"";
    }

    public static void main(String[] args) throws Exception {
        if (args.length != 3) {
            throw new IllegalArgumentException("URL, user and fixture password are required");
        }
        Class.forName("com.mysql.cj.jdbc.Driver");
        try (Connection connection = DriverManager.getConnection(args[0], args[1], args[2])) {
            NativeSession nativeSession = (NativeSession) ((JdbcConnection) connection).getSession();
            Socket socket = nativeSession.getProtocol().getSocketConnection().getMysqlSocket();
            if (!(socket instanceof SSLSocket)) {
                throw new IllegalStateException("JDBC did not establish TLS");
            }
            SSLSession session = ((SSLSocket) socket).getSession();
            byte[] digest = MessageDigest.getInstance("SHA-256").digest(session.getPeerCertificates()[0].getEncoded());
            StringBuilder hash = new StringBuilder();
            for (byte value : digest) {
                hash.append(String.format("%02x", value & 255));
            }
            try (Statement statement = connection.createStatement();
                 ResultSet rows = statement.executeQuery("SELECT @@server_uuid,DATABASE(),CURRENT_USER()")) {
                if (!rows.next()) {
                    throw new IllegalStateException("JDBC physical identity row missing");
                }
                System.out.println("{\"status\":\"accepted\",\"server_sha256\":" + quote(hash.toString())
                        + ",\"tls\":" + quote(session.getProtocol()) + ",\"cipher\":" + quote(session.getCipherSuite())
                        + ",\"server_uuid\":" + quote(rows.getString(1)) + ",\"database\":" + quote(rows.getString(2))
                        + ",\"account\":" + quote(rows.getString(3)) + ",\"driver\":" + quote(connection.getMetaData().getDriverVersion()) + "}");
            }
        } catch (SQLException error) {
            boolean tlsError = false;
            Throwable cause = error;
            for (int depth = 0; Objects.nonNull(cause) && depth < 12; depth++, cause = cause.getCause()) {
                tlsError |= cause instanceof SSLHandshakeException || cause instanceof CertificateException;
            }
            System.out.println("{\"status\":\"refused\",\"tls_error\":" + tlsError
                    + ",\"sqlstate\":" + quote(error.getSQLState()) + ",\"vendor\":" + error.getErrorCode() + "}");
            System.exit(2);
        }
    }
}
