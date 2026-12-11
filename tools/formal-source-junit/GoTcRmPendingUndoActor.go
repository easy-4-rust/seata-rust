// Copyright 2026 Seata-Rust contributors. Licensed under the Apache License, Version 2.0.
package main

import (
	"context"
	"crypto/sha256"
	"database/sql"
	"encoding/hex"
	"encoding/json"
	"errors"
	"flag"
	"fmt"
	"os"
	"path/filepath"
	"time"

	seatasql "seata.apache.org/seata-go/v2/pkg/datasource/sql"
	"seata.apache.org/seata-go/v2/pkg/datasource/sql/undo"
	"seata.apache.org/seata-go/v2/pkg/discovery"
	"seata.apache.org/seata-go/v2/pkg/protocol/message"
	"seata.apache.org/seata-go/v2/pkg/remoting"
	"seata.apache.org/seata-go/v2/pkg/remoting/config"
	getty "seata.apache.org/seata-go/v2/pkg/remoting/getty"
	"seata.apache.org/seata-go/v2/pkg/remoting/loadbalance"
	client "seata.apache.org/seata-go/v2/pkg/remoting/processor/client"
	"seata.apache.org/seata-go/v2/pkg/rm"
	rmgetty "seata.apache.org/seata-go/v2/pkg/rm/remoting/getty"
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
func wait(directory, marker string) {
	deadline := time.Now().Add(45 * time.Second)
	for {
		if _, err := os.Stat(filepath.Join(directory, marker)); err == nil {
			return
		}
		check(time.Now().Before(deadline), "original registration observation timed out: "+marker)
		time.Sleep(20 * time.Millisecond)
	}
}

func main() {
	check(len(os.Args) == 7, "endpoint, directory, DSN, mode, direction and observation file required")
	endpoint, directory, dsn := os.Args[1], os.Args[2], os.Args[3]
	mode, requested, observation := os.Args[4], os.Args[5], os.Args[6]
	check((mode == "prepare" || mode == "recover") && (requested == "commit" || requested == "rollback"), "invalid restart actor mode")
	volume := filepath.VolumeName(directory)
	check(volume == "D:" || volume == "E:", "runtime must stay on D/E")
	writeJSON(directory, "process.json", map[string]interface{}{"pid": os.Getpid(), "mode": mode, "direction": requested})
	log.InitWithOption(filepath.Join(directory, "sdk.log"), log.InfoLevel)
	config.InitTransportConfig(&config.TransportConfig{Protocol: "seata"})
	loadbalance.InitLoadBalanceConfig(loadbalance.Config{Type: "RandomLoadBalance", VirtualNodes: 10})
	client.RegisterProcessor()
	must(discovery.InitRegistryWithError(&discovery.ServiceConfig{VgroupMapping: map[string]string{"go_interop": "go_cluster"},
		Grouplist: map[string]string{"go_cluster": endpoint}}, &discovery.RegistryConfig{Type: "file"}))
	flags := flag.NewFlagSet("native-getty-rm", flag.ContinueOnError)
	var cfg config.Config
	var rmConfig rm.Config
	var undoConfig undo.Config
	var workerConfig seatasql.AsyncWorkerConfig
	cfg.RegisterFlagsWithPrefix("getty", flags)
	rmConfig.RegisterFlagsWithPrefix("rm", flags)
	undoConfig.RegisterFlagsWithPrefix("undo", flags)
	workerConfig.RegisterFlagsWithPrefix("async", flags)
	must(flags.Parse(nil))
	cfg.ReconnectInterval = int(time.Second)
	cfg.SessionConfig.CronPeriod = 250 * time.Millisecond
	cfg.SessionConfig.WaitTimeout = 100 * time.Millisecond
	cfg.SessionConfig.MaxMsgLen = 65536
	rm.InitRm(rm.RmConfig{Config: rmConfig, ApplicationID: "go-sdk", TxServiceGroup: "go_interop"})
	rm.SetRMRemotingInstance(&rmgetty.GettyRMRemoting{})
	remoting.RegisterSessionOpenHook(rm.GetRmCacheInstance().RegisterCachedResources)
	seatasql.InitAT(undoConfig, workerConfig)
	seatasql.Init()
	tmConfig := tm.TmConfig{CommitRetryCount: 1, RollbackRetryCount: 1, DefaultGlobalTransactionTimeout: time.Minute}
	tm.InitTm(tmConfig)
	tm.SetGlobalTransactionManager(&transactiongetty.GettyGlobalTransactionManager{})
	getty.InitGetty(&cfg, &config.SeataConfig{ApplicationID: "go-sdk", TxServiceGroup: "go_interop"})
	wait(directory, "registration-verified")
	// 调用原 AT 驱动，原 OpenConnector/ATSourceManager 负责生成 RM 登记。
	db, err := sql.Open(seatasql.SeataATMySQLDriver, dsn)
	result := map[string]interface{}{"sql_open_returned_nil": err == nil, "database_opened": db != nil}
	if err != nil {
		result["error"] = err.Error()
	}
	raw, encodeErr := json.MarshalIndent(result, "", "  ")
	must(encodeErr)
	must(os.WriteFile(filepath.Join(directory, "open-result.json"), raw, 0600))
	must(err)
	defer db.Close()
	// 独立观察器须确认注册，原函数返回 nil 本身不能释放业务写入。
	wait(directory, "rm-observation-ready")
	observed, err := os.ReadFile(filepath.Join(directory, "rm-identified"))
	must(err)
	check(string(observed) == "true", "ORIGINAL_GO_RM_REGISTRATION_REJECTED_AFTER_SQL_OPEN_NIL")
	db.SetMaxOpenConns(1)
	writeJSON(directory, "sdk-profile.json", map[string]interface{}{
		"rm_report_success_config": rm.GetRmConfig().ReportSuccessEnable,
		"undo_serializer":          undoConfig.LogSerialization,
		"at_pool_max_open":         db.Stats().MaxOpenConnections,
		"tm_commit_retry_count":    tmConfig.CommitRetryCount,
		"tm_rollback_retry_count":  tmConfig.RollbackRetryCount,
		"getty_reconnect_interval": cfg.ReconnectInterval,
		"getty_cron_period_ns":     cfg.SessionConfig.CronPeriod,
		"getty_wait_timeout_ns":    cfg.SessionConfig.WaitTimeout,
		"getty_max_msg_len":        cfg.SessionConfig.MaxMsgLen,
	})
	direct, err := sql.Open("mysql", dsn)
	must(err)
	defer direct.Close()
	direct.SetMaxOpenConns(2)
	if mode == "recover" {
		// 仅观察器读取旧 XID；不把该文件装入 RM，不作为 Undo/分支恢复来源。
		raw, err := os.ReadFile(observation)
		must(err)
		var phase struct {
			XID string `json:"xid"`
		}
		must(json.Unmarshal(raw, &phase))
		check(phase.XID != "", "missing observed original XID")
		wait(directory, requested+"-recovery-release")
		reply, err := getty.GetGettyRemotingClient().SendSyncRequest(message.GlobalStatusRequest{AbstractGlobalEndRequest: message.AbstractGlobalEndRequest{Xid: phase.XID}})
		must(err)
		status, ok := reply.(message.GlobalStatusResponse)
		expected, amount, id, undoRemaining := 9, 93, 1, 0
		if requested == "rollback" {
			expected, amount, id, undoRemaining = 11, 200, 2, 0
		}
		check(ok && status.ResultCode == message.ResultCodeSuccess && int(status.GlobalStatus) == expected, "restarted RM original global status differs")
		var final, remaining int
		must(direct.QueryRow("SELECT amount FROM orders WHERE id=?", id).Scan(&final))
		must(direct.QueryRow("SELECT COUNT(*) FROM undo_log WHERE xid=?", phase.XID).Scan(&remaining))
		check(final == amount && remaining == undoRemaining, "restarted RM callback state differs")
		writeJSON(directory, requested+"-finished.json", map[string]interface{}{"xid": phase.XID, "direction": requested, "status": expected, "final": final, "undo_remaining": remaining, "pid": os.Getpid(), "mode": mode})
		wait(directory, requested+"-observation-release")
		fmt.Println("GO_AT_RM_PENDING_UNDO_RECOVERY_VERIFIED " + requested)
		return
	}
	intentional := errors.New("owned original Go AT rollback decision")
	identities := make(map[string]bool)
	for index, direction := range []string{"commit", "rollback"} {
		if direction != requested {
			continue
		}
		id, initial := index+1, (index+1)*100
		var xid string
		err := tm.WithGlobalTx(context.Background(), &tm.GtxConfig{Name: "go-at-" + direction, Timeout: time.Minute, Propagation: tm.Required}, func(ctx context.Context) error {
			xid = tm.GetXID(ctx)
			check(xid != "" && !identities[xid], "missing or reused original XID")
			identities[xid] = true
			tx, err := db.BeginTx(ctx, nil)
			if err != nil {
				return err
			}
			defer tx.Rollback()
			result, err := tx.ExecContext(ctx, "UPDATE orders SET amount=amount-7 WHERE id=?", id)
			if err != nil {
				return err
			}
			count, err := result.RowsAffected()
			if err != nil {
				return err
			}
			check(count == 1, "original update affected row count differs")
			if err := tx.Commit(); err != nil {
				return err
			}
			var after int
			must(direct.QueryRow("SELECT amount FROM orders WHERE id=?", id).Scan(&after))
			check(after == initial-7, "phase-one business value differs")
			var branch int64
			var original []byte
			var undoContext string
			must(direct.QueryRow("SELECT branch_id,rollback_info,context FROM undo_log WHERE xid=?", xid).Scan(&branch, &original, &undoContext))
			sum := sha256.Sum256(original)
			writeJSON(directory, direction+"-phase-one.json", map[string]interface{}{"xid": xid, "branch_id": branch, "direction": direction, "resource": dsn, "id": id, "initial": initial, "after": after, "undo_hex": hex.EncodeToString(original), "undo_sha256": hex.EncodeToString(sum[:]), "undo_context": undoContext})
			wait(directory, direction+"-decision-release")
			if direction == "rollback" {
				return intentional
			}
			return nil
		})
		check(err != nil, "prepare actor unexpectedly received a successful decision")
		panic("prepare actor survived the required forced process loss: " + err.Error())
	}
}

func writeJSON(directory, name string, value interface{}) {
	raw, err := json.MarshalIndent(value, "", "  ")
	must(err)
	temporary := filepath.Join(directory, name+".tmp")
	must(os.WriteFile(temporary, raw, 0600))
	must(os.Rename(temporary, filepath.Join(directory, name)))
}
