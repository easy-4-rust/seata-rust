import com.fasterxml.jackson.databind.JsonNode;
import com.fasterxml.jackson.databind.ObjectMapper;
import com.mysql.cj.jdbc.MysqlDataSource;
import com.sun.net.httpserver.HttpExchange;
import com.sun.net.httpserver.HttpServer;
import io.seatarust.compat.mysql.JavaAtWriterAdmission;
import java.lang.reflect.Proxy;
import java.net.InetSocketAddress;
import java.nio.file.Files;
import java.nio.file.Path;
import java.nio.file.StandardCopyOption;
import java.nio.file.StandardOpenOption;
import java.sql.Connection;
import java.sql.PreparedStatement;
import java.sql.ResultSet;
import java.sql.SQLException;
import java.time.ZoneOffset;
import java.util.HashSet;
import java.util.LinkedHashMap;
import java.util.Map;
import java.util.Objects;
import java.util.Set;
import java.util.UUID;
import java.util.concurrent.Executors;
import javax.servlet.http.HttpServletRequest;
import org.apache.seata.common.Constants;
import org.apache.seata.common.holder.ObjectHolder;
import org.apache.seata.config.ConfigurationFactory;
import org.apache.seata.core.context.RootContext;
import org.apache.seata.integration.http.TransactionPropagationInterceptor;
import org.apache.seata.rm.RMClient;
import org.apache.seata.rm.datasource.ConnectionProxy;
import org.apache.seata.rm.datasource.DataSourceProxy;
import org.apache.seata.rm.datasource.undo.parser.JacksonUndoLogParser;
import org.springframework.mock.env.MockEnvironment;
import org.springframework.util.StringUtils;

/** 原 Java HTTP 拦截器绑定实际请求身份，再由原 RM/DataSourceProxy 参与同一全局事务。 */
public final class JavaHttpGlobalParticipant {
    private static final ObjectMapper JSON = new ObjectMapper();

    /** 参数为独占目录；启动配置不接受 XID/BranchId，不通过文件接收业务事务身份。 */
    public static void main(String[] args) throws Exception {
        Path work = Path.of(args[0]);JsonNode config = JSON.readTree(work.resolve("java-config.json").toFile());
        if (config.has("xid") || config.has("rust_branch_id")) { throw new IllegalStateException("HTTP must own incoming identity"); }
        String endpoint=config.path("endpoint").asText();
        ObjectHolder.INSTANCE.setObject(Constants.OBJECT_KEY_SPRING_CONFIGURABLE_ENVIRONMENT,
                new MockEnvironment().withProperty("seata.config.type","file").withProperty("seata.config.file.name","file").withProperty("seata.registry.type","file"));
        System.setProperty("service.vgroupMapping.cross_lock","default");System.setProperty("service.default.grouplist",endpoint);
        System.setProperty("transport.enableRmClientBatchSendRequest","false");System.setProperty("client.undo.logSerialization","jackson");
        System.setProperty("client.undo.compress.enable","false");System.setProperty("client.rm.reportSuccessEnable","true");
        if (!endpoint.equals(ConfigurationFactory.getInstance().getConfig("service.default.grouplist"))) { throw new IllegalStateException("Original TC endpoint differs"); }
        JacksonUndoLogParser.setZoneOffset(ZoneOffset.UTC);RMClient.init("http-global-java","cross_lock");
        MysqlDataSource direct=new MysqlDataSource();direct.setURL(config.path("resource").asText());direct.setUser("root");direct.setPassword(config.path("password").asText());
        direct.setUseSSL(false);direct.setAllowPublicKeyRetrieval(true);direct.setTinyInt1isBit(true);direct.setUseInformationSchema(true);
        direct.setServerTimezone("UTC");direct.setSessionVariables("time_zone='+00:00'");
        DataSourceProxy proxy=new DataSourceProxy(direct);
        if (!config.path("resource").asText().equals(proxy.getResourceId()) || !ConnectionProxy.IS_REPORT_SUCCESS_ENABLE) { throw new IllegalStateException("Original resource/report differs"); }
        HttpServer server=HttpServer.create(new InetSocketAddress("127.0.0.1",0),8);var executor=Executors.newSingleThreadExecutor();server.setExecutor(executor);
        server.createContext("/participant",exchange -> handle(exchange,work,config,direct,proxy));server.start();
        publish(work,"java-http-ready.json",Map.of("port",server.getAddress().getPort(),"pid",ProcessHandle.current().pid()));
        try {
            long deadline=System.nanoTime()+180_000_000_000L;
            while (!Files.exists(work.resolve("java-stop"))) {
                if (System.nanoTime()>deadline) { throw new IllegalStateException("Original HTTP global observation missing"); }
                Thread.sleep(20);
            }
        } finally { server.stop(0);executor.shutdown(); }
        System.exit(0);
    }

    private static void handle(HttpExchange exchange,Path work,JsonNode config,MysqlDataSource direct,DataSourceProxy proxy) {
        TransactionPropagationInterceptor interceptor=new TransactionPropagationInterceptor();
        HttpServletRequest request=(HttpServletRequest)Proxy.newProxyInstance(JavaHttpGlobalParticipant.class.getClassLoader(),new Class<?>[]{HttpServletRequest.class},
                (receiver,method,args)-> {
                    if ("getHeader".equals(method.getName())) { return exchange.getRequestHeaders().getFirst((String)args[0]); }
                    throw new UnsupportedOperationException(method.getName());
                });
        Map<String,Object> phase=new LinkedHashMap<>();phase.put("context_before",RootContext.getXID());boolean cleaned=false;
        try {
            if (Files.exists(work.resolve("java-phase.json"))) { throw new IllegalStateException("Business HTTP retried"); }
            if (Objects.nonNull(RootContext.getXID())) { throw new IllegalStateException("Java HTTP worker leaked context"); }
            var values=exchange.getRequestHeaders().get(RootContext.KEY_XID);
            if (Objects.isNull(values) || values.size()!=1) { throw new IllegalStateException("Exactly one original HTTP identity required"); }
            if (!interceptor.preHandle(request,null,null)) { throw new IllegalStateException("Original interceptor refused"); }
            String xid=RootContext.getXID();if (!StringUtils.hasText(xid)) { throw new IllegalStateException("Original HTTP XID absent"); }
            phase.put("xid",xid);phase.put("pid",ProcessHandle.current().pid());phase.put("resource",proxy.getResourceId());
            phase.put("report_success_enabled",true);phase.put("launcher",false);phase.put("identity_source","original_http_interceptor");
            Set<Long> existing=branches(direct,xid);
            try (ConnectionProxy connection=proxy.getConnection()) {
                connection.setAutoCommit(false);
                JavaAtWriterAdmission.verify(connection,UUID.fromString(config.path("server_uuid").asText()),config.path("schema").asText(),1);
                try {
                    try (PreparedStatement statement=connection.prepareStatement("UPDATE same_global_records SET v=v+20 WHERE id=1")) {
                        if (statement.executeUpdate()!=1) { throw new IllegalStateException("Original Java update count differs"); }
                    }
                    if ("java_failure".equals(config.path("mode").asText())) {
                        try (PreparedStatement statement=connection.prepareStatement("INSERT INTO same_global_records(id,v) VALUES(1,999)")) { statement.executeUpdate(); }
                        throw new IllegalStateException("Actual duplicate must fail");
                    }
                    connection.commit();phase.put("outcome","committed");
                } catch (SQLException error) {
                    if (!"java_failure".equals(config.path("mode").asText()) || error.getErrorCode()!=1062) { throw error; }
                    connection.rollback();phase.put("outcome","local_rollback");phase.put("mysql_error",1062);
                }
            }
            int count=0;
            try (Connection observer=direct.getConnection();PreparedStatement statement=observer.prepareStatement("SELECT branch_id,rollback_info FROM undo_log WHERE xid=? AND log_status=0")) {
                statement.setString(1,xid);
                try (ResultSet rows=statement.executeQuery()) {
                    while (rows.next()) {
                        long branch=rows.getLong(1);if (existing.contains(branch)) { continue; }count++;
                        phase.put("branch_id",branch);Files.write(work.resolve("java.undo.json"),rows.getBytes(2),StandardOpenOption.CREATE_NEW);
                    }
                }
            }
            if (count!=("java_failure".equals(config.path("mode").asText())?0:1)) { throw new IllegalStateException("Original Java Normal Undo count differs"); }
            phase.put("normal_undo",count);
            interceptor.afterCompletion(request,null,null,null);cleaned=true;phase.put("context_after",RootContext.getXID());
            if (Objects.nonNull(RootContext.getXID())) { throw new IllegalStateException("Original HTTP cleanup failed"); }
            publish(work,"java-phase.json",phase);
            byte[] body=JSON.writeValueAsBytes(phase);exchange.getResponseHeaders().set("Connection","close");
            exchange.sendResponseHeaders("java_failure".equals(config.path("mode").asText())?409:200,body.length);exchange.getResponseBody().write(body);
        } catch (Exception error) {
            try { publish(work,"java-handler-error.json",Map.of("error",error.toString()));exchange.sendResponseHeaders(500,-1); } catch (Exception ignored) { /* 原错误已尽力保留。 */ }
        } finally {
            if (!cleaned) {
                try { interceptor.afterCompletion(request,null,null,null); }
                catch (Exception error) {
                    try { publish(work,"java-cleanup-error.json",Map.of("error",error.toString())); }
                    catch (Exception ignored) { /* 原阶段缺失仍使本次验收失败。 */ }
                }
            }
            exchange.close();
        }
    }
    private static Set<Long> branches(MysqlDataSource direct,String xid) throws Exception {
        Set<Long> ids=new HashSet<>();
        try (Connection connection=direct.getConnection();PreparedStatement statement=connection.prepareStatement("SELECT branch_id FROM undo_log WHERE xid=? AND log_status=0")) {
            statement.setString(1,xid);try (ResultSet rows=statement.executeQuery()) { while (rows.next()) { ids.add(rows.getLong(1)); } }
        }
        return ids;
    }
    private static void publish(Path work,String name,Object value) throws Exception {
        Files.write(work.resolve(name+".tmp"),JSON.writeValueAsBytes(value),StandardOpenOption.CREATE_NEW);
        Files.move(work.resolve(name+".tmp"),work.resolve(name),StandardCopyOption.ATOMIC_MOVE);
    }
}
