import com.fasterxml.jackson.databind.ObjectMapper;
import com.mysql.cj.jdbc.MysqlDataSource;
import java.nio.file.Files;
import java.nio.file.Path;
import java.sql.Connection;
import java.sql.PreparedStatement;
import java.sql.ResultSet;
import java.util.Arrays;
import org.apache.seata.rm.datasource.xa.XAXid;
import org.apache.seata.rm.datasource.xa.XAXidBuilder;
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
import org.apache.seata.rm.datasource.xa.ConnectionProxyXA;
import org.apache.seata.rm.datasource.xa.DataSourceProxyXA;
import org.apache.seata.tm.DefaultTransactionManager;
import org.springframework.mock.env.MockEnvironment;
import org.springframework.util.StringUtils;

/** 原 Java 2.5 RM/XA 和二阶段处理器实际访问业务库；不替换任何原 SDK 对象。 */
public final class Java250TcXaActor {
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
            tm = TmNettyRemotingClient.getInstance("java-sdk", "interop", "fixture-ak", "owned-fixture-signing-secret");
            tm.init();
            RMClient.init("java-sdk", "interop"); rmStarted = true;
            MysqlDataSource direct = new MysqlDataSource();
            direct.setURL(args[4]); direct.setUser("root"); direct.setPassword(args[5]);
            direct.setUseSSL(false); direct.setAllowPublicKeyRetrieval(true); direct.setUseInformationSchema(true);
            direct.setServerTimezone("UTC"); direct.setSessionVariables("time_zone='+00:00'");
            DataSourceProxyXA proxy = new DataSourceProxyXA(direct);
            if (!args[4].equals(proxy.getResourceId())) throw new IllegalStateException("resource ID differs");
            StringBuilder origins = new StringBuilder();
            for (Class<?> type : new Class<?>[] {DefaultTransactionManager.class, RMClient.class,
                    org.apache.seata.rm.DefaultResourceManager.class, org.apache.seata.rm.DefaultRMHandler.class,
                    DataSourceProxyXA.class, ConnectionProxyXA.class, org.apache.seata.rm.datasource.DataSourceManager.class,
                    org.apache.seata.rm.datasource.xa.ResourceManagerXA.class, RmNettyRemotingClient.class,
                    org.apache.seata.sqlparser.druid.DruidDelegatingSQLRecognizerFactory.class,
                    com.alibaba.druid.sql.SQLUtils.class, com.mysql.cj.jdbc.Driver.class}) {
                origins.append(type.getName()).append("|").append(type.getProtectionDomain().getCodeSource().getLocation()).append("\n");
            }
            Files.writeString(output.resolve("origins.txt"), origins);
            DefaultTransactionManager transactions = new DefaultTransactionManager();
            execute("commit", 1, 100, transactions, proxy, direct, output);
            execute("rollback", 2, 200, transactions, proxy, direct, output);
            System.out.println("JAVA250_ORIGINAL_XA_MYSQL_COMMIT_ROLLBACK_VERIFIED");
        } finally {
            try {
                try { if (Objects.nonNull(tm)) tm.destroy(); }
                finally { if (rmStarted) RmNettyRemotingClient.getInstance().destroy(); }
            } finally { bridge.close(); }
        }
    }

    private static void execute(String direction, int id, int initial, DefaultTransactionManager transactions,
            DataSourceProxyXA proxy, MysqlDataSource direct, Path output) throws Exception {
        String xid = transactions.begin("java-sdk", "interop", "java-xa-" + direction, 60000);
        if (!StringUtils.hasText(xid)) throw new IllegalStateException("begin missing XID");
        RootContext.bind(xid);
        try (Connection connection = proxy.getConnection()) {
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
        if (amount(direct, id) != initial) throw new IllegalStateException("prepared XA business became visible");
        phase.put("pid", ProcessHandle.current().pid());
        try (Connection connection = direct.getConnection(); PreparedStatement statement = connection.prepareStatement("XA RECOVER")) {
            try (ResultSet rows = statement.executeQuery()) {
                if (!rows.next()) throw new IllegalStateException("original prepared XA missing");
                int gtridLength = rows.getInt("gtrid_length"); int bqualLength = rows.getInt("bqual_length"); byte[] data = rows.getBytes("data");
                if (data.length != gtridLength + bqualLength) throw new IllegalStateException("XA encoding length differs");
                XAXid original = XAXidBuilder.build(Arrays.copyOfRange(data,0,gtridLength),Arrays.copyOfRange(data,gtridLength,data.length));
                if (!xid.equals(original.getGlobalXid()) || original.getBranchId() <= 0 || rows.getInt("formatID") != original.getFormatId()) throw new IllegalStateException("original XA identity differs");
                phase.put("branch_id",original.getBranchId());phase.put("format_id",original.getFormatId());phase.put("gtrid_length",gtridLength);phase.put("bqual_length",bqualLength);phase.put("data_hex",java.util.HexFormat.of().formatHex(data));
                if (rows.next()) throw new IllegalStateException("unexpected extra prepared XA");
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
