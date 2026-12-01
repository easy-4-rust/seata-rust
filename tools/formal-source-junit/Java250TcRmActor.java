import com.fasterxml.jackson.databind.ObjectMapper;
import com.mysql.cj.jdbc.MysqlDataSource;
import java.nio.file.Files;
import java.nio.file.Path;
import java.sql.Connection;
import java.sql.PreparedStatement;
import java.sql.ResultSet;
import java.time.ZoneOffset;
import java.util.LinkedHashMap;
import java.util.Map;
import java.util.Objects;
import org.apache.seata.common.Constants;
import org.apache.seata.common.holder.ObjectHolder;
import org.apache.seata.core.context.RootContext;
import org.apache.seata.core.model.GlobalStatus;
import org.apache.seata.core.rpc.netty.RmNettyRemotingClient;
import org.apache.seata.core.rpc.netty.TmNettyRemotingClient;
import org.apache.seata.rm.RMClient;
import org.apache.seata.rm.datasource.ConnectionProxy;
import org.apache.seata.rm.datasource.DataSourceProxy;
import org.apache.seata.rm.datasource.undo.BranchUndoLog;
import org.apache.seata.rm.datasource.undo.parser.JacksonUndoLogParser;
import org.apache.seata.tm.DefaultTransactionManager;
import org.springframework.mock.env.MockEnvironment;
import org.springframework.util.StringUtils;

/** 原 Java 2.5 RM/AT/Undo 和二阶段处理器实际访问业务库；不替换任何原 SDK 对象。 */
public final class Java250TcRmActor {
    private static final ObjectMapper JSON = new ObjectMapper();

    /** 参数为 TC 地址、PKI、输出目录、业务 JDBC URL 和独占夹具密码；成功退出前排空桥接器。 */
    public static void main(String[] args) {
        try { run(args); System.exit(0); }
        catch (Throwable error) { error.printStackTrace(); System.exit(1); }
    }

    private static void run(String[] args) throws Exception {
        Path output = Path.of(args[3]);
        JavaTcTlsBridge bridge = new JavaTcTlsBridge(args[0], Integer.parseInt(args[1]), Path.of(args[2]), output.resolve("wire"));
        TmNettyRemotingClient tm = null;
        boolean rmStarted = false;
        try {
            ObjectHolder.INSTANCE.setObject(Constants.OBJECT_KEY_SPRING_CONFIGURABLE_ENVIRONMENT,
                new MockEnvironment().withProperty("seata.config.type", "file").withProperty("seata.config.file.name", "file").withProperty("seata.registry.type", "file"));
            System.setProperty("service.vgroupMapping.interop", "default");
            System.setProperty("service.default.grouplist", bridge.address());
            System.setProperty("transport.enableTmClientBatchSendRequest", "true");
            System.setProperty("transport.enableRmClientBatchSendRequest", "true");
            System.setProperty("client.rm.reportSuccessEnable", "true");
            System.setProperty("client.undo.logSerialization", "jackson");
            System.setProperty("client.undo.compress.enable", "false");
            System.setProperty(org.apache.seata.common.ConfigurationKeys.RPC_TM_REQUEST_TIMEOUT, "5000");
            JacksonUndoLogParser.setZoneOffset(ZoneOffset.UTC);
            tm = TmNettyRemotingClient.getInstance("java-sdk", "interop", "fixture-ak", "owned-fixture-signing-secret");
            tm.init();
            RMClient.init("java-sdk", "interop"); rmStarted = true;
            if (!ConnectionProxy.IS_REPORT_SUCCESS_ENABLE) throw new IllegalStateException("success reporting not enabled");
            MysqlDataSource direct = new MysqlDataSource();
            direct.setURL(args[4]); direct.setUser("root"); direct.setPassword(args[5]);
            direct.setUseSSL(false); direct.setAllowPublicKeyRetrieval(true); direct.setUseInformationSchema(true);
            direct.setServerTimezone("UTC"); direct.setSessionVariables("time_zone='+00:00'");
            DataSourceProxy proxy = new DataSourceProxy(direct);
            if (!args[4].equals(proxy.getResourceId())) throw new IllegalStateException("resource ID differs");
            StringBuilder origins = new StringBuilder();
            for (Class<?> type : new Class<?>[] {DefaultTransactionManager.class, RMClient.class,
                    org.apache.seata.rm.DefaultResourceManager.class, org.apache.seata.rm.DefaultRMHandler.class,
                    DataSourceProxy.class, ConnectionProxy.class, org.apache.seata.rm.datasource.DataSourceManager.class,
                    JacksonUndoLogParser.class, RmNettyRemotingClient.class,
                    org.apache.seata.sqlparser.druid.DruidDelegatingSQLRecognizerFactory.class,
                    com.alibaba.druid.sql.SQLUtils.class, com.mysql.cj.jdbc.Driver.class}) {
                origins.append(type.getName()).append("|").append(type.getProtectionDomain().getCodeSource().getLocation()).append("\n");
            }
            Files.writeString(output.resolve("origins.txt"), origins);
            DefaultTransactionManager transactions = new DefaultTransactionManager();
            execute("commit", 1, 100, transactions, proxy, direct, output);
            execute("rollback", 2, 200, transactions, proxy, direct, output);
            System.out.println("JAVA250_ORIGINAL_RM_MYSQL_AT_COMMIT_ROLLBACK_VERIFIED");
        } finally {
            try {
                try { if (Objects.nonNull(tm)) tm.destroy(); }
                finally { if (rmStarted) RmNettyRemotingClient.getInstance().destroy(); }
            } finally { bridge.close(); }
        }
    }

    private static void execute(String direction, int id, int initial, DefaultTransactionManager transactions,
            DataSourceProxy proxy, MysqlDataSource direct, Path output) throws Exception {
        String xid = transactions.begin("java-sdk", "interop", "java-at-" + direction, 60000);
        if (!StringUtils.hasText(xid)) throw new IllegalStateException("begin missing XID");
        RootContext.bind(xid);
        try (ConnectionProxy connection = proxy.getConnection()) {
            connection.setAutoCommit(false);
            try (PreparedStatement statement = connection.prepareStatement("UPDATE orders SET amount=amount-7 WHERE id=?")) {
                statement.setInt(1, id);
                if (statement.executeUpdate() != 1) throw new IllegalStateException("business update count differs");
            }
            connection.commit();
        } finally { RootContext.unbind(); }
        Map<String, Object> phase = new LinkedHashMap<>();
        phase.put("xid", xid); phase.put("direction", direction); phase.put("resource", proxy.getResourceId());
        phase.put("id", id); phase.put("initial", initial); phase.put("after", amount(direct, id));
        if (amount(direct, id) != initial - 7) throw new IllegalStateException("phase one business value differs");
        try (Connection connection = direct.getConnection(); PreparedStatement statement = connection.prepareStatement(
                "SELECT branch_id,rollback_info,context FROM undo_log WHERE xid=?")) {
            statement.setString(1, xid);
            try (ResultSet rows = statement.executeQuery()) {
                if (!rows.next()) throw new IllegalStateException("original Undo missing");
                long branch = rows.getLong(1); byte[] undo = rows.getBytes(2);
                JacksonUndoLogParser parser = new JacksonUndoLogParser();
                parser.init();
                BranchUndoLog parsed = parser.decode(undo);
                if (!xid.equals(parsed.getXid()) || parsed.getBranchId() != branch || parsed.getSqlUndoLogs().size() != 1)
                    throw new IllegalStateException("original parser identity differs");
                phase.put("branch_id", branch); phase.put("undo_hex", java.util.HexFormat.of().formatHex(undo));
                phase.put("undo_context", rows.getString(3));
                if (rows.next()) throw new IllegalStateException("duplicate original Undo");
            }
        }
        Files.write(output.resolve(direction + "-phase-one.json"), JSON.writeValueAsBytes(phase));
        await(output.resolve(direction + "-decision-release"));
        GlobalStatus expected = "commit".equals(direction) ? GlobalStatus.Committed : GlobalStatus.Rollbacked;
        GlobalStatus actual = "commit".equals(direction) ? transactions.commit(xid) : transactions.rollback(xid);
        if (actual != expected || transactions.getStatus(xid) != expected) throw new IllegalStateException("global decision differs");
        long deadline = System.nanoTime() + 15_000_000_000L;
        while (undoCount(direct, xid) != 0) {
            if (System.nanoTime() > deadline) throw new IllegalStateException("original Undo cleanup exceeded");
            Thread.sleep(20);
        }
        int finalAmount = "commit".equals(direction) ? initial - 7 : initial;
        if (amount(direct, id) != finalAmount) throw new IllegalStateException("actual business final value differs");
        phase.put("final", finalAmount); phase.put("global_status", expected.name()); phase.put("undo_remaining", 0);
        Files.write(output.resolve(direction + "-finished.json"), JSON.writeValueAsBytes(phase));
        await(output.resolve(direction + "-observation-release"));
    }

    private static int amount(MysqlDataSource direct, int id) throws Exception {
        try (Connection connection = direct.getConnection(); PreparedStatement statement = connection.prepareStatement("SELECT amount FROM orders WHERE id=?")) {
            statement.setInt(1, id);
            try (ResultSet rows = statement.executeQuery()) {
                if (!rows.next()) throw new IllegalStateException("business row missing");
                return rows.getInt(1);
            }
        }
    }

    private static long undoCount(MysqlDataSource direct, String xid) throws Exception {
        try (Connection connection = direct.getConnection(); PreparedStatement statement = connection.prepareStatement("SELECT COUNT(*) FROM undo_log WHERE xid=?")) {
            statement.setString(1, xid);
            try (ResultSet rows = statement.executeQuery()) { rows.next(); return rows.getLong(1); }
        }
    }

    private static void await(Path signal) throws Exception {
        long deadline = System.nanoTime() + 60_000_000_000L;
        while (!Files.exists(signal)) {
            if (System.nanoTime() > deadline) throw new IllegalStateException("controller signal missing: " + signal.getFileName());
            Thread.sleep(20);
        }
    }
}
