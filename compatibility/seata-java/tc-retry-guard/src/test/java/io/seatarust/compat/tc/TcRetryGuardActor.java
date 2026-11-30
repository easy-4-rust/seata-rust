package io.seatarust.compat.tc;

import java.lang.reflect.Field;
import java.util.concurrent.CountDownLatch;
import java.util.concurrent.ScheduledExecutorService;
import java.util.concurrent.Executors;
import java.util.concurrent.TimeUnit;
import java.util.concurrent.atomic.AtomicBoolean;
import java.util.concurrent.atomic.AtomicInteger;
import org.apache.seata.core.store.DistributedLockDO;
import org.apache.seata.core.store.DistributedLocker;
import org.apache.seata.server.session.SessionHolder;
import org.apache.seata.common.Constants;
import org.apache.seata.common.holder.ObjectHolder;
import org.springframework.core.env.StandardEnvironment;

/** 使用真实 SessionHolder 字节码验证重试返回值与锁释放；不冒充数据库事务联试。 */
public final class TcRetryGuardActor {
    private TcRetryGuardActor() { }

    private static void need(boolean value, String message) {
        if (!value) { throw new AssertionError(message); }
    }

    public static void main(String[] args) throws Exception {
        System.setProperty("file.listener.enabled", "false");
        System.setProperty("config.type", "file");
        System.setProperty("seata.config.type", "file");
        System.setProperty("config.file.name", System.getProperty("user.dir") + "/actor-file.conf");
        ObjectHolder.INSTANCE.setObject(Constants.OBJECT_KEY_SPRING_CONFIGURABLE_ENVIRONMENT, new StandardEnvironment());
        AtomicBoolean acquire = new AtomicBoolean(true);
        AtomicBoolean acquireFailure = new AtomicBoolean(false);
        AtomicBoolean releaseFailure = new AtomicBoolean(false);
        AtomicInteger releases = new AtomicInteger();
        AtomicInteger calls = new AtomicInteger();
        DistributedLocker locker = new DistributedLocker() {
            @Override
            public boolean acquireLock(DistributedLockDO ignored) {
                if (acquireFailure.get()) { throw new IllegalStateException("owned acquire failure"); }
                return acquire.get();
            }
            @Override
            public boolean releaseLock(DistributedLockDO ignored) {
                releases.incrementAndGet();
                if (releaseFailure.get()) { throw new IllegalStateException("owned release failure"); }
                return true;
            }
        };
        Field field = SessionHolder.class.getDeclaredField("DISTRIBUTED_LOCKER");
        field.setAccessible(true);
        Object previous = field.get(null);
        field.set(null, locker);
        try {
            acquire.set(false);
            need(!SessionHolder.distributedLockAndExecute("denied", calls::incrementAndGet)
                && calls.get() == 0 && releases.get() == 0, "denied lock ran callback or released unowned lock");
            acquire.set(true);
            need(SessionHolder.distributedLockAndExecute("success", calls::incrementAndGet)
                && calls.get() == 1 && releases.get() == 1, "successful callback changed semantics");
            acquireFailure.set(true);
            need(!SessionHolder.distributedLockAndExecute("acquire-failure", calls::incrementAndGet)
                && calls.get() == 1 && releases.get() == 1, "failed acquire must not release");
            acquireFailure.set(false);
            releaseFailure.set(true);
            need(SessionHolder.distributedLockAndExecute("release-failure", calls::incrementAndGet)
                && calls.get() == 2 && releases.get() == 2, "completed callback must not be retried after release failure");
            releaseFailure.set(false);
            need(!SessionHolder.distributedLockAndExecute("callback-failure", () -> {
                throw new IllegalStateException("owned database interruption");
            }) && releases.get() == 3, "callback failure reported as executed; scheduler would stop");

            // 复现外层调度器仅在 false 时重新安排任务的真实约定。
            ScheduledExecutorService scheduler = Executors.newSingleThreadScheduledExecutor();
            CountDownLatch completed = new CountDownLatch(1);
            AtomicInteger attempts = new AtomicInteger();
            Runnable[] task = new Runnable[1];
            task[0] = () -> {
                boolean executed = SessionHolder.distributedLockAndExecute("scheduled", () -> {
                    if (attempts.incrementAndGet() == 1) { throw new IllegalStateException("first scan interrupted"); }
                    completed.countDown();
                });
                if (!executed) { scheduler.schedule(task[0], 1, TimeUnit.MILLISECONDS); }
            };
            try {
                scheduler.execute(task[0]);
                need(completed.await(2, TimeUnit.SECONDS) && attempts.get() == 2,
                    "scan did not resume after interruption");
            } finally {
                scheduler.shutdownNow();
                need(scheduler.awaitTermination(2, TimeUnit.SECONDS), "owned scheduler still alive");
            }
            System.out.println("TC_RETRY_GUARD_ACTOR_VERIFIED cases=6");
        } finally {
            field.set(null, previous);
        }
    }
}
