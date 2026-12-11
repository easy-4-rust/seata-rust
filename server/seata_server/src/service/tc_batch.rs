use seata_protocol::{
    protocol::{MergedWarpMessage, RpcMessage},
    Message, RequestType,
};
use std::collections::HashSet;
/// 原生信封、平面合并与同一入站编号域准入；失败不部分占用编号或执行子请求。
/// 对应 Java: MergedWarpMessage / AbstractTCInboundHandler 的合并遍历职责；补充显式有界准入。
pub(super) struct TcBatch;
impl TcBatch {
    /// 参数为原合并载荷；仅完整有界、受支持的平面子请求集合返回 true。
    pub(super) fn valid(batch: &MergedWarpMessage) -> bool {
        !batch.msgs.is_empty()
            && batch.msgs.len() <= 128
            && batch.msgs.len() == batch.msg_ids.len()
            && batch.msgs.iter().all(|child| {
                matches!(
                    child,
                    Message::GlobalBeginRequest(_)
                        | Message::GlobalCommitRequest(_)
                        | Message::GlobalRollbackRequest(_)
                        | Message::GlobalStatusRequest(_)
                        | Message::BranchRegisterRequest(_)
                        | Message::BranchReportRequest(_)
                        | Message::GlobalLockQueryRequest(_)
                )
            })
    }
    /// 参数为原帧、会话编号历史及总预算；返回是否原子预留父子编号，失败不修改历史。
    pub(super) fn reserve(frame: &RpcMessage, history: &mut HashSet<i32>, maximum: usize) -> bool {
        let Some(body) = &frame.body else {
            return false;
        };
        let mut ids = vec![frame.id];
        if let Message::MergedWarpMessage(batch) = body {
            if !matches!(
                frame.message_type,
                RequestType::RequestSync | RequestType::RequestOneway
            ) || !Self::valid(batch)
            {
                return false;
            }
            ids.extend(&batch.msg_ids);
        } else {
            // 原 Go SDK 异步登记仍等待回应，仅开放登记类型，普通事务 oneway 继续拒绝。
            let asynchronous_registration = frame.message_type == RequestType::RequestOneway
                && matches!(
                    body,
                    Message::RegisterTMRequest(_) | Message::RegisterRMRequest(_)
                );
            if frame.message_type != RequestType::RequestSync && !asynchronous_registration {
                return false;
            }
        }
        if history.len().saturating_add(ids.len()) > maximum {
            return false;
        }
        let mut reserved = HashSet::new();
        for id in ids {
            if history.contains(&id) || !reserved.insert(id) {
                return false;
            }
        }
        history.extend(reserved);
        true
    }
}
#[cfg(test)]
mod tests {
    use super::TcBatch;
    use seata_protocol::{
        protocol::{MergedWarpMessage, RpcMessage},
        transaction::GlobalBeginRequest,
        CompressorType, Message, RequestType, SerializerType,
    };
    use std::collections::HashSet;
    fn begin() -> Message {
        Message::GlobalBeginRequest(GlobalBeginRequest {
            timeout: 1000,
            transaction_name: None,
        })
    }
    fn frame(ids: Vec<i32>) -> RpcMessage {
        RpcMessage {
            id: 70,
            message_type: RequestType::RequestOneway,
            codec: SerializerType::Seata,
            compressor: CompressorType::None,
            head_map: Default::default(),
            body: Some(Message::MergedWarpMessage(MergedWarpMessage {
                msgs: ids.iter().map(|_| begin()).collect(),
                msg_ids: ids,
            })),
        }
    }
    #[test]
    fn malformed_batch_or_budget_failure_preserves_the_complete_history() {
        let original = HashSet::from([1, 2]);
        for ids in [vec![], vec![9, 9], vec![70], vec![1], vec![-1, 0, i32::MAX]] {
            let mut history = original.clone();
            assert!(!TcBatch::reserve(&frame(ids), &mut history, 5));
            assert_eq!(history, original);
        }
        let mut nested = frame(vec![9]);
        if let Some(Message::MergedWarpMessage(batch)) = &mut nested.body {
            batch.msgs = vec![Message::MergedWarpMessage(MergedWarpMessage {
                msgs: vec![begin()],
                msg_ids: vec![10],
            })];
        }
        let mut history = original.clone();
        assert!(!TcBatch::reserve(&nested, &mut history, 10));
        assert_eq!(history, original);
    }
    #[test]
    fn signed_children_and_parent_share_one_atomic_inbound_budget() {
        let mut history = HashSet::from([1, 2]);
        assert!(TcBatch::reserve(
            &frame(vec![-1, 0, i32::MAX]),
            &mut history,
            6
        ));
        assert_eq!(history, HashSet::from([1, 2, 70, -1, 0, i32::MAX]));
        let original = history.clone();
        assert!(!TcBatch::reserve(&frame(vec![-7]), &mut history, 10));
        assert_eq!(history, original);
    }
    #[test]
    fn async_registration_keeps_the_same_history_budget_and_denies_ordinary_oneway() {
        use seata_protocol::protocol::RegisterTMRequest;
        let mut request = frame(vec![]);
        request.body = Some(Message::RegisterTMRequest(RegisterTMRequest {
            version: "2.1.0".into(),
            application_id: "go".into(),
            transaction_service_group: "interop".into(),
            extra_data: String::new(),
        }));
        let mut history = HashSet::from([1]);
        assert!(TcBatch::reserve(&request, &mut history, 2));
        let original = history.clone();
        assert!(!TcBatch::reserve(&request, &mut history, 3));
        request.id = 71;
        assert!(!TcBatch::reserve(&request, &mut history, 2));
        assert_eq!(history, original);
        request.body = Some(begin());
        assert!(!TcBatch::reserve(&request, &mut history, 3));
        assert_eq!(history, original);
    }
}
