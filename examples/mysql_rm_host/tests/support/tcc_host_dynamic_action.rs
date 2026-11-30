use crate::dynamic::TccDynamicAction;
use seata_tcc::{BusinessActionContext, TccBusinessAction, TccError, TccTransaction};
use std::{future::Future, pin::Pin};

/// 正常宿主联试的真实动态动作，二阶段拒绝过时参数及丢失精度的上下文。
/// 对应 Java: BusinessActionContextUtil；Rust 宿主动态上下文验收扩展。
#[derive(Debug)]
pub struct TccHostDynamicAction {
    immediate: bool,
}
impl TccHostDynamicAction {
    /// 参数为是否先立即报告；返回使用原事务报告能力并保留精确 JSON 的业务实现。
    pub fn new(immediate: bool) -> Self {
        Self { immediate }
    }
    fn delegate(&self) -> TccDynamicAction {
        TccDynamicAction {
            immediate: self.immediate,
            precision_only: false,
            catch_report_error: false,
            failure_mode: None,
        }
    }
    fn expected(&self, context: &BusinessActionContext) -> Result<(), TccError> {
        for (key, expected) in [
            ("id", "2"),
            ("amount", "9"),
            ("useTCCFence", "true"),
            ("precise", "1.23000000000000000000000000001"),
        ] {
            if context.get_action_context(key).map(|value| value.get()) != Some(expected) {
                return Err(TccError::Business);
            }
        }
        // 固定 Java util 把复合值转换为 JSON 字符串；解码字符串，不把内层数值转为 f64。
        for (key, expected) in [
            ("array", "[1,2]"),
            (
                "object",
                r#"{"a":1,"precise":1.23000000000000000000000000001}"#,
            ),
        ] {
            let encoded = context.get_action_context(key).ok_or(TccError::Business)?;
            let decoded: String =
                serde_json::from_str(encoded.get()).map_err(|_| TccError::Business)?;
            if decoded != expected {
                return Err(TccError::Business);
            }
        }
        if context.get_action_context("final").map(|value| value.get())
            != self.immediate.then_some("9")
        {
            return Err(TccError::Business);
        }
        Ok(())
    }
}
impl TccBusinessAction for TccHostDynamicAction {
    fn try_action<'a>(
        &'a self,
        context: &'a BusinessActionContext,
        transaction: &'a mut dyn TccTransaction,
    ) -> Pin<Box<dyn Future<Output = Result<bool, TccError>> + Send + 'a>> {
        Box::pin(async move { self.delegate().try_action(context, transaction).await })
    }
    fn try_action_with_context<'a>(
        &'a self,
        context: &'a mut BusinessActionContext,
        transaction: &'a mut dyn TccTransaction,
    ) -> Pin<Box<dyn Future<Output = Result<bool, TccError>> + Send + 'a>> {
        Box::pin(async move {
            self.delegate()
                .try_action_with_context(context, transaction)
                .await
        })
    }
    fn confirm<'a>(
        &'a self,
        context: &'a BusinessActionContext,
        transaction: &'a mut dyn TccTransaction,
    ) -> Pin<Box<dyn Future<Output = Result<bool, TccError>> + Send + 'a>> {
        Box::pin(async move {
            self.expected(context)?;
            self.delegate().confirm(context, transaction).await
        })
    }
    fn cancel<'a>(
        &'a self,
        context: &'a BusinessActionContext,
        transaction: &'a mut dyn TccTransaction,
    ) -> Pin<Box<dyn Future<Output = Result<bool, TccError>> + Send + 'a>> {
        Box::pin(async move {
            self.expected(context)?;
            self.delegate().cancel(context, transaction).await
        })
    }
}
