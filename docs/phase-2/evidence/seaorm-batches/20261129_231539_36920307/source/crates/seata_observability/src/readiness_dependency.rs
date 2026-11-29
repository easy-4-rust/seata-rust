use std::{
    sync::{Arc, Mutex},
    time::{Duration, Instant},
};

/// 显式依赖的有期限成功采样；初始、失败、过期或锁损坏均未就绪，不持有业务权限。
/// 对应 Java: 容器依赖健康门禁职责；Rust 显式有效期扩展。
#[derive(Clone, Default)]
pub struct ReadinessDependency {
    state: Arc<Mutex<(bool, Option<Instant>)>>,
}
impl ReadinessDependency {
    /// 无参数；返回初始未就绪的共享依赖，成功采样须显式发布有效期。
    pub fn new() -> Self {
        Self::default()
    }

    /// 参数为正数且至多 60 秒的有效期；返回是否发布成功，非法期限会撤销旧成功。
    /// 期限从本次调用开始；调用方只应在实际检查成功后调用，不得复用过期结果续租。
    pub fn mark_healthy_for(&self, lifetime: Duration) -> bool {
        let Ok(mut state) = self.state.lock() else {
            return false;
        };
        if state.0 {
            return false;
        }
        state.1 = if lifetime.is_zero() || lifetime > Duration::from_secs(60) {
            None
        } else {
            Instant::now().checked_add(lifetime)
        };
        state.1.is_some()
    }

    /// 无参数；撤销所有克隆的成功采样，后续须重新完成实际检查才能恢复。
    pub fn mark_unhealthy(&self) {
        if let Ok(mut state) = self.state.lock() {
            state.1 = None;
        }
    }

    /// 无参数；永久关闭所有克隆，取消拥有者后迟到的成功采样也不能重新开放。
    pub fn close(&self) {
        if let Ok(mut state) = self.state.lock() {
            *state = (true, None);
        }
    }

    /// 无参数；返回成功采样尚未过期的只读结论，不执行外部检查或延长有效期。
    pub fn is_ready(&self) -> bool {
        self.state.lock().is_ok_and(|state| {
            !state.0 && state.1.is_some_and(|deadline| Instant::now() < deadline)
        })
    }
}

#[cfg(test)]
#[allow(clippy::unwrap_used)]
mod tests {
    use super::ReadinessDependency;
    use std::time::{Duration, Instant};

    #[test]
    fn failed_and_invalid_observations_revoke_shared_success() {
        let source = ReadinessDependency::new();
        assert!(!source.is_ready());
        assert!(source.mark_healthy_for(Duration::from_secs(60)));
        assert!(source.clone().is_ready());
        source.clone().mark_unhealthy();
        assert!(!source.is_ready());
        assert!(source.mark_healthy_for(Duration::from_secs(1)));
        assert!(!source.mark_healthy_for(Duration::ZERO));
        assert!(!source.is_ready());
        assert!(source.mark_healthy_for(Duration::from_secs(1)));
        assert!(!source.mark_healthy_for(Duration::from_secs(61)));
        assert!(!source.is_ready());
        source.close();
        assert!(!source.mark_healthy_for(Duration::from_secs(1)));
        assert!(!source.is_ready());
    }

    #[test]
    fn stale_success_is_not_renewed_by_reading() {
        let source = ReadinessDependency::new();
        source.state.lock().unwrap().1 = Some(Instant::now() - Duration::from_secs(1));
        assert!(!source.is_ready());
        assert!(!source.clone().is_ready());
    }

    #[test]
    fn poisoned_observer_is_permanently_unready() {
        let source = ReadinessDependency::new();
        let other = source.clone();
        let _ = std::thread::spawn(move || {
            let _guard = other.state.lock().unwrap();
            panic!("owned observer failure");
        })
        .join();
        assert!(!source.is_ready());
        assert!(!source.mark_healthy_for(Duration::from_secs(1)));
        source.mark_unhealthy();
        assert!(!source.is_ready());
    }
}
