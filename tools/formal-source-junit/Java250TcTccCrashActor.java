import org.apache.seata.rm.tcc.api.BusinessActionContext;
import org.apache.seata.rm.tcc.api.BusinessActionContextParameter;
import org.apache.seata.rm.tcc.api.LocalTCC;
import org.apache.seata.rm.tcc.api.TwoPhaseBusinessAction;
import org.apache.seata.integration.tx.api.util.ProxyUtil;
import org.apache.seata.rm.fence.SpringFenceHandler;
import org.springframework.jdbc.core.JdbcTemplate;
import org.springframework.jdbc.datasource.DataSourceTransactionManager;
import org.springframework.transaction.support.TransactionSynchronizationManager;
import org.springframework.transaction.support.TransactionTemplate;
import com.fasterxml.jackson.databind.ObjectMapper;
import com.mysql.cj.jdbc.MysqlDataSource;
import java.nio.file.Files;
import java.nio.file.Path;
import java.sql.Connection;
import java.sql.PreparedStatement;
import java.sql.ResultSet;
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
import org.apache.seata.tm.DefaultTransactionManager;
import org.springframework.mock.env.MockEnvironment;
import org.springframework.util.StringUtils;

/** 原 Java 2.5 RM/TCC 和二阶段处理器实际访问业务库；不替换任何原 SDK 对象。 */
public final class Java250TcTccCrashActor {
    private static final ObjectMapper JSON = new ObjectMapper();

    /** 参数为 TC 地址、PKI、输出目录、业务 JDBC URL 和独占夹具密码；成功退出前排空桥接器。 */
    public static void main(String[] args) {
        try { run(args); System.exit(0); }
        catch (Throwable error) { error.printStackTrace(); System.exit(1); }
    }

    private static void run(String[] args) throws Exception {
        Path output = Path.of(args[3]);
        JavaTcTccCrashBridge bridge = new JavaTcTccCrashBridge(args[0], Integer.parseInt(args[1]), Path.of(args[2]), output.resolve("wire"));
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
            System.setProperty(org.apache.seata.common.ConfigurationKeys.RPC_TM_REQUEST_TIMEOUT, "15000");
            tm = TmNettyRemotingClient.getInstance("java-sdk", "interop", "fixture-ak", "owned-fixture-signing-secret");
            tm.init();
            RMClient.init("java-sdk", "interop"); rmStarted = true;
            MysqlDataSource direct = new MysqlDataSource();
            direct.setURL(args[4]); direct.setUser("root"); direct.setPassword(args[5]);
            direct.setUseSSL(false); direct.setAllowPublicKeyRetrieval(true); direct.setUseInformationSchema(true);
            direct.setServerTimezone("UTC"); direct.setSessionVariables("time_zone='+00:00'");
            SpringFenceHandler.setDataSource(direct);
            SpringFenceHandler.setTransactionTemplate(new TransactionTemplate(new DataSourceTransactionManager(direct)));
            OrderAction target = new OrderAction(); target.configure(direct, output);
            OrderAction proxy = ProxyUtil.createProxy(target, "owned-order-action");
            if (proxy.getClass() == target.getClass()) throw new IllegalStateException("original TCC proxy not created");
            Files.writeString(output.resolve("proxy-class.txt"),proxy.getClass().getName());
            StringBuilder origins = new StringBuilder();
            for (Class<?> type : new Class<?>[] {DefaultTransactionManager.class, RMClient.class,
                    org.apache.seata.rm.DefaultResourceManager.class, org.apache.seata.rm.DefaultRMHandler.class,
                    ProxyUtil.class, org.apache.seata.rm.tcc.interceptor.TccActionInterceptorHandler.class,
                    org.apache.seata.rm.tcc.TCCResourceManager.class, SpringFenceHandler.class,
                    org.apache.seata.integration.tx.api.fence.DefaultCommonFenceHandler.class,
                    org.apache.seata.rm.tcc.api.BusinessActionContextUtil.class, RmNettyRemotingClient.class,
                    com.alibaba.druid.sql.SQLUtils.class, com.mysql.cj.jdbc.Driver.class}) {
                origins.append(type.getName()).append("|").append(type.getProtectionDomain().getCodeSource().getLocation()).append("\n");
            }
            Files.writeString(output.resolve("origins.txt"), origins);
            DefaultTransactionManager transactions = new DefaultTransactionManager();
            execute("commit", 1, 100, transactions, proxy, direct, output);
            execute("rollback", 2, 200, transactions, proxy, direct, output);
            System.out.println("JAVA250_ORIGINAL_TCC_TC_CRASH_RECOVERED");
        } finally {
            try {
                try { if (Objects.nonNull(tm)) tm.destroy(); }
                finally { if (rmStarted) RmNettyRemotingClient.getInstance().destroy(); }
            } finally { bridge.close(); }
        }
    }

    private static void execute(String direction, int id, int initial, DefaultTransactionManager transactions,
            OrderAction proxy, MysqlDataSource direct, Path output) throws Exception {
        String xid = transactions.begin("java-sdk", "interop", "java-tcc-" + direction, 60000);
        if (!StringUtils.hasText(xid)) throw new IllegalStateException("begin missing XID");
        RootContext.bind(xid);
        BusinessActionContext context = new BusinessActionContext();
        try {
            if (!proxy.tryOrder(context, id, 7, direction, "原始JavaTCC参数")) throw new IllegalStateException("original TCC Try false");
        } finally { RootContext.unbind(); }
        Map<String,Object> phase = new LinkedHashMap<>();
        phase.put("xid",xid);phase.put("direction",direction);phase.put("resource","java-tcc-order-action");
        phase.put("id",id);phase.put("initial",initial);phase.put("after",amount(direct,id));phase.put("pid",ProcessHandle.current().pid());
        phase.put("branch_id",context.getBranchId());phase.put("action_context",new LinkedHashMap<>(context.getActionContext()));
        if (amount(direct,id)!=initial-7) throw new IllegalStateException("TCC Try business amount differs");
        Files.write(output.resolve(direction + "-phase-one.json"), JSON.writeValueAsBytes(phase));
        await(output.resolve(direction + "-decision-release"));
        GlobalStatus expected = "commit".equals(direction) ? GlobalStatus.Committed : GlobalStatus.Rollbacked;
        Map<String,Object> decision = new LinkedHashMap<>();decision.put("xid",xid);decision.put("pid",ProcessHandle.current().pid());
        try {
            GlobalStatus actual = "commit".equals(direction) ? transactions.commit(xid) : transactions.rollback(xid);
            decision.put("initial_status",actual.name());
            throw new IllegalStateException("TC kill unexpectedly produced an acknowledged decision");
        } catch (org.apache.seata.core.exception.TransactionException | org.apache.seata.common.exception.FrameworkException error) {
            decision.put("unknown_outcome",true);decision.put("error_class",error.getClass().getName());decision.put("error_message",error.getMessage());
        }
        Files.write(output.resolve(direction+"-decision-returned.json"),JSON.writeValueAsBytes(decision));
        await(output.resolve(direction+"-retry-response-released"));
        long recoveryDeadline=System.nanoTime()+90_000_000_000L;
        while (transactions.getStatus(xid)!=expected) {
            if (System.nanoTime()>recoveryDeadline) throw new IllegalStateException("original TC retry did not finish");
            Thread.sleep(50);
        }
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


    /** 原代理增强的业务对象；SQL复用原SpringFenceHandler所绑定的本地事务。 */
    @LocalTCC
    public static class OrderAction {
        private JdbcTemplate jdbc;
        private Path output;
        public OrderAction() {}
        public void configure(MysqlDataSource dataSource,Path directory) {jdbc=new JdbcTemplate(dataSource);output=directory;}
        @TwoPhaseBusinessAction(name="java-tcc-order-action",commitMethod="confirm",rollbackMethod="cancel",isDelayReport=true,useTCCFence=true)
        public boolean tryOrder(BusinessActionContext context,
                @BusinessActionContextParameter(paramName="id") int id,
                @BusinessActionContextParameter(paramName="amount") int amount,
                @BusinessActionContextParameter(paramName="direction") String direction,
                @BusinessActionContextParameter(paramName="marker") String marker) throws Exception {
            apply(context,"try",-7);context.addActionContext("receipt","原始JavaTCC回执");record(context,"try");return true;
        }
        public boolean confirm(BusinessActionContext context) throws Exception {apply(context,"confirm",0);record(context,"confirm");return true;}
        public boolean cancel(BusinessActionContext context) throws Exception {apply(context,"cancel",7);record(context,"cancel");return true;}
        private void apply(BusinessActionContext context,String phase,int delta) {
            if (Objects.isNull(context)||!TransactionSynchronizationManager.isActualTransactionActive()) throw new IllegalStateException("original Fence transaction missing");
            Object value=context.getActionContext("id");
            if (!(value instanceof Number)) throw new IllegalStateException("TCC id missing");
            int id=((Number)value).intValue();
            if (((Number)value).doubleValue()!=id||id<1||id>2||!Integer.valueOf(7).equals(context.getActionContext("amount",Integer.class))||!"原始JavaTCC参数".equals(context.getActionContext("marker"))) throw new IllegalStateException("original TCC params differ");
            if (!"try".equals(phase)&&!"原始JavaTCC回执".equals(context.getActionContext("receipt"))) throw new IllegalStateException("updated original context lost");
            if (jdbc.update("INSERT INTO tcc_actions(xid,branch_id,phase,order_id,amount_delta) VALUES(?,?,?,?,?)",context.getXid(),context.getBranchId(),phase,id,delta)!=1) throw new IllegalStateException("TCC journal insert differs");
            if (delta!=0&&jdbc.update("UPDATE orders SET amount=amount+? WHERE id=?",delta,id)!=1) throw new IllegalStateException("TCC business update differs");
        }
        private void record(BusinessActionContext context,String phase) throws Exception {
            Map<String,Object> value=new LinkedHashMap<>();value.put("xid",context.getXid());value.put("branch_id",context.getBranchId());value.put("action_name",context.getActionName());value.put("action_context",new LinkedHashMap<>(context.getActionContext()));value.put("pid",ProcessHandle.current().pid());
            Files.write(output.resolve(context.getActionContext("direction")+"-"+phase+"-context.json"),JSON.writeValueAsBytes(value));
        }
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
