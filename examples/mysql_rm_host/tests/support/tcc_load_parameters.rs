use std::time::Duration;

/// 持续负载夹具的显式时间、速率和事务预算，不扩大生产宿主配置。
/// 对应 Java: 无直接对象；原 TC/TCC 长期运行验收的 Rust 有界参数扩展。
#[derive(Clone, Copy, Debug)]
pub struct TccLoadParameters {
    pub duration: Duration,
    pub round_interval: Duration,
    pub maximum_globals: u64,
}
impl TccLoadParameters {
    /// 参数为秒、每组毫秒和总事务上限；返回可运行的有界负载计划。
    pub fn new(seconds: u64, interval_ms: u64, maximum_globals: u64) -> Result<Self, &'static str> {
        if !(1..=7200).contains(&seconds)
            || !(2000..=60000).contains(&interval_ms)
            || !(4..=20000).contains(&maximum_globals)
            || maximum_globals % 4 != 0
        {
            return Err("bounded duration, rate and complete four-worker rounds required");
        }
        Ok(Self {
            duration: Duration::from_secs(seconds),
            round_interval: Duration::from_millis(interval_ms),
            maximum_globals,
        })
    }
}

#[cfg(test)]
#[allow(clippy::unwrap_used)]
mod tests {
    use super::TccLoadParameters;

    #[test]
    fn invalid_duration_and_rate_are_rejected() {
        for (seconds, interval) in [(0, 2000), (7201, 2000), (3600, 0), (3600, 1999)] {
            assert!(TccLoadParameters::new(seconds, interval, 20000).is_err());
        }
    }

    #[test]
    fn transaction_cap_must_fit_complete_four_worker_rounds() {
        for cap in [0, 3, 5, 20004, u64::MAX] {
            assert!(TccLoadParameters::new(3600, 2000, cap).is_err());
        }
    }

    #[test]
    fn one_hour_plan_and_explicit_short_smoke_are_representable() {
        let full = TccLoadParameters::new(3600, 2000, 20000).unwrap();
        assert_eq!(full.duration.as_secs(), 3600);
        assert_eq!(full.round_interval.as_millis(), 2000);
        assert_eq!(full.maximum_globals, 20000);
        assert!(TccLoadParameters::new(8, 2000, 32).is_ok());
    }
}
