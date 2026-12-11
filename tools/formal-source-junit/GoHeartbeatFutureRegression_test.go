// Copyright 2026 Seata-Rust contributors. Licensed under the Apache License, Version 2.0.
package getty_test

import (
	"path/filepath"
	"testing"
	"time"

	"seata.apache.org/seata-go/v2/pkg/protocol/message"
	"seata.apache.org/seata-go/v2/pkg/remoting/config"
	"seata.apache.org/seata-go/v2/pkg/remoting/getty"
	client "seata.apache.org/seata-go/v2/pkg/remoting/processor/client"
	"seata.apache.org/seata-go/v2/pkg/util/log"
)

func TestOwnedHeartbeatCannotRemoveSameIDBusinessFuture(t *testing.T) {
	// 原全局 logger 持有文件直到进程退出；写入 D 盘测试包自有目录，由运行器在退出后归档。
	log.InitWithOption(filepath.Join("logs", "owned-heartbeat.log"), log.InfoLevel)
	config.InitTransportConfig(&config.TransportConfig{Protocol: "seata"})
	client.RegisterProcessor()
	request := message.RpcMessage{ID: 6, Type: message.RequestTypeRequestSync,
		Body: message.GlobalCommitRequest{AbstractGlobalEndRequest: message.AbstractGlobalEndRequest{Xid: "owned-heartbeat:6"}}}
	future, cleanup := getty.OwnedInstallHeartbeatCollisionFuture(request)
	defer cleanup()
	handler := getty.GetGettyClientHandlerInstance()
	// 原 OnMessage 不使用该 session 参数；通过实际注册处理器处理同编号 PONG。
	handler.OnMessage(nil, message.RpcMessage{ID: request.ID, Type: message.RequestTypeHeartbeatResponse, Body: message.HeartBeatMessagePong})
	if getty.GetGettyRemotingClient().GetMessageFuture(request.ID) != future {
		t.Fatal("PONG removed the pending business future with the same numeric ID")
	}
	select {
	case <-future.Done:
		t.Fatal("heartbeat completed a business waiter")
	default:
	}
	response := message.GlobalCommitResponse{AbstractGlobalEndResponse: message.AbstractGlobalEndResponse{
		AbstractTransactionResponse: message.AbstractTransactionResponse{AbstractResultMessage: message.AbstractResultMessage{ResultCode: message.ResultCodeSuccess}},
		GlobalStatus:                message.GlobalStatus(9)}}
	handler.OnMessage(nil, message.RpcMessage{ID: request.ID, Type: message.RequestTypeResponse, Body: response})
	select {
	case <-future.Done:
		actual, ok := future.Response.(message.GlobalCommitResponse)
		if !ok || actual.GlobalStatus != message.GlobalStatus(9) {
			t.Fatal("business response did not reach its original waiter")
		}
	case <-time.After(time.Second):
		t.Fatal("actual business response did not wake the original waiter")
	}
	if getty.GetGettyRemotingClient().GetMessageFuture(request.ID) != nil {
		t.Fatal("completed business future was not cleaned up")
	}
}
