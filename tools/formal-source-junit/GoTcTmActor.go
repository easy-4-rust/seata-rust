// Copyright 2026 Seata-Rust contributors. Licensed under the Apache License, Version 2.0.
package main

import (
	"context"
	"encoding/json"
	"errors"
	"flag"
	"fmt"
	"os"
	"path/filepath"
	"time"

	"seata.apache.org/seata-go/v2/pkg/discovery"
	"seata.apache.org/seata-go/v2/pkg/protocol/message"
	"seata.apache.org/seata-go/v2/pkg/remoting/config"
	getty "seata.apache.org/seata-go/v2/pkg/remoting/getty"
	"seata.apache.org/seata-go/v2/pkg/remoting/loadbalance"
	client "seata.apache.org/seata-go/v2/pkg/remoting/processor/client"
	"seata.apache.org/seata-go/v2/pkg/tm"
	transactiongetty "seata.apache.org/seata-go/v2/pkg/tm/transaction/getty"
	"seata.apache.org/seata-go/v2/pkg/util/log"
)

func must(err error) {
	if err != nil {
		panic(err)
	}
}
func check(ok bool, message string) {
	if !ok {
		panic(message)
	}
}

func main() {
	check(len(os.Args) == 3, "endpoint and owned runtime directory required")
	endpoint, directory := os.Args[1], os.Args[2]
	volume := filepath.VolumeName(directory)
	check(volume == "D:" || volume == "E:", "runtime must stay on D/E")
	log.InitWithOption(filepath.Join(directory, "sdk.log"), log.InfoLevel)
	config.InitTransportConfig(&config.TransportConfig{Protocol: "seata"})
	loadbalance.InitLoadBalanceConfig(loadbalance.Config{Type: "RandomLoadBalance", VirtualNodes: 10})
	client.RegisterProcessor()
	must(discovery.InitRegistryWithError(&discovery.ServiceConfig{VgroupMapping: map[string]string{"go_interop": "go_cluster"},
		Grouplist: map[string]string{"go_cluster": endpoint}}, &discovery.RegistryConfig{Type: "file"}))
	var cfg config.Config
	flags := flag.NewFlagSet("native-getty", flag.ContinueOnError)
	cfg.RegisterFlagsWithPrefix("getty", flags)
	must(flags.Parse(nil))
	cfg.ReconnectInterval = int(time.Second)
	cfg.SessionConfig.CronPeriod = 250 * time.Millisecond
	cfg.SessionConfig.WaitTimeout = 100 * time.Millisecond
	cfg.SessionConfig.MaxMsgLen = 65536
	getty.InitGetty(&cfg, &config.SeataConfig{ApplicationID: "go-sdk", TxServiceGroup: "go_interop"})
	tm.InitTm(tm.TmConfig{CommitRetryCount: 1, RollbackRetryCount: 1, DefaultGlobalTransactionTimeout: time.Minute})
	tm.SetGlobalTransactionManager(&transactiongetty.GettyGlobalTransactionManager{})
	// 只等待独立观察到原 SDK 注册响应；不自行登记或更改原网络消息。
	deadline := time.Now().Add(10 * time.Second)
	for {
		if _, err := os.Stat(filepath.Join(directory, "registration-verified")); err == nil {
			break
		}
		check(time.Now().Before(deadline), "original SDK registration was not acknowledged")
		time.Sleep(20 * time.Millisecond)
	}
	records := make([]map[string]interface{}, 0, 2)
	intentional := errors.New("owned original Go rollback decision")
	for _, direction := range []string{"commit", "rollback"} {
		var xid string
		err := tm.WithGlobalTx(context.Background(), &tm.GtxConfig{Name: "go-native-" + direction, Timeout: time.Minute, Propagation: tm.Required},
			func(ctx context.Context) error {
				xid = tm.GetXID(ctx)
				check(xid != "", "original TM did not bind XID")
				if direction == "rollback" {
					return intentional
				}
				return nil
			})
		if direction == "commit" {
			must(err)
		} else {
			check(errors.Is(err, intentional), "original rollback error differs")
		}
		reply, err := getty.GetGettyRemotingClient().SendSyncRequest(message.GlobalStatusRequest{
			AbstractGlobalEndRequest: message.AbstractGlobalEndRequest{Xid: xid}})
		must(err)
		status, ok := reply.(message.GlobalStatusResponse)
		expected := 9
		if direction == "rollback" {
			expected = 11
		}
		check(ok && status.ResultCode == message.ResultCodeSuccess && int(status.GlobalStatus) == expected, "actual global status differs")
		records = append(records, map[string]interface{}{"xid": xid, "direction": direction, "status": expected})
	}
	check(records[0]["xid"] != records[1]["xid"], "XID reused")
	raw, err := json.MarshalIndent(records, "", "  ")
	must(err)
	must(os.WriteFile(filepath.Join(directory, "transactions.json"), raw, 0600))
	fmt.Println("ORIGINAL_GO_TM_COMMIT_ROLLBACK_STATUS_VERIFIED")
}
