use crate::RetryTask;

/// 一次持久调度预留结果；预算耗尽和竞争跳过都不发送业务回调。
/// 对应 Java: org.apache.seata.server.coordinator.DefaultCoordinator 的重试准入职责。
pub(crate) enum Reservation {
    Reserved(RetryTask),
    Exhausted,
    Skipped,
}
