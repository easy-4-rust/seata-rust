// Copyright 2026 Seata-Rust contributors. Licensed under the Apache License, Version 2.0.
package getty

import "seata.apache.org/seata-go/v2/pkg/protocol/message"

// OwnedInstallHeartbeatCollisionFuture 仅由外部测试安装真实业务 future，不编入 SDK 运行时。
func OwnedInstallHeartbeatCollisionFuture(request message.RpcMessage) (*message.MessageFuture, func()) {
	client := GetGettyRemotingClient()
	future := message.NewMessageFuture(request)
	client.gettyRemoting.futures.Store(request.ID, future)
	return future, func() { client.RemoveMessageFuture(request.ID) }
}
