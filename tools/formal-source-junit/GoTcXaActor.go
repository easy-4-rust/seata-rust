// Copyright 2026 Seata-Rust contributors. Licensed under the Apache License, Version 2.0.
package main

import (
	"context"
	"database/sql"
	"encoding/json"
	"errors"
	"flag"
	"fmt"
	"os"
	"path/filepath"
	"time"

	seatasql "seata.apache.org/seata-go/v2/pkg/datasource/sql"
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
	check(len(os.Args) == 4, "endpoint, directory and DSN required")
	endpoint, directory, dsn := os.Args[1], os.Args[2], os.Args[3]
	volume := filepath.VolumeName(directory)
	check(volume == "D:" || volume == "E:", "runtime must stay on D/E")
	writeJSON(directory, "process.json", map[string]interface{}{"pid": os.Getpid()})
	log.InitWithOption(filepath.Join(directory, "sdk.log"), log.InfoLevel)
	config.InitTransportConfig(&config.TransportConfig{Protocol: "seata"})
	loadbalance.InitLoadBalanceConfig(loadbalance.Config{Type: "RandomLoadBalance", VirtualNodes: 10})
	client.RegisterProcessor()
	must(discovery.InitRegistryWithError(&discovery.ServiceConfig{VgroupMapping: map[string]string{"go_interop": "go_cluster"},
		Grouplist: map[string]string{"go_cluster": endpoint}}, &discovery.RegistryConfig{Type: "file"}))
	flags := flag.NewFlagSet("native-getty-rm", flag.ContinueOnError)
	var cfg config.Config
	var rmConfig rm.Config
	var xaConfig seatasql.XAConfig
	cfg.RegisterFlagsWithPrefix("getty", flags)
	rmConfig.RegisterFlagsWithPrefix("rm", flags)
	xaConfig.RegisterFlagsWithPrefix("xa", flags)
	must(flags.Parse(nil))
	cfg.ReconnectInterval = int(time.Second)
	cfg.SessionConfig.CronPeriod = 250 * time.Millisecond
	cfg.SessionConfig.WaitTimeout = 100 * time.Millisecond
	cfg.SessionConfig.MaxMsgLen = 65536
	rm.InitRm(rm.RmConfig{Config: rmConfig, ApplicationID: "go-sdk", TxServiceGroup: "go_interop"})
	rm.SetRMRemotingInstance(&rmgetty.GettyRMRemoting{})
	remoting.RegisterSessionOpenHook(rm.GetRmCacheInstance().RegisterCachedResources)
	seatasql.InitXA(xaConfig)
	seatasql.Init()
	tmConfig := tm.TmConfig{CommitRetryCount: 1, RollbackRetryCount: 1, DefaultGlobalTransactionTimeout: time.Minute}
	tm.InitTm(tmConfig)
	tm.SetGlobalTransactionManager(&transactiongetty.GettyGlobalTransactionManager{})
	getty.InitGetty(&cfg, &config.SeataConfig{ApplicationID: "go-sdk", TxServiceGroup: "go_interop"})
	wait(directory, "registration-verified")
	// 调用原 XA 驱动，原 OpenConnector/XAResourceManager 负责生成 RM 登记。
	db, err := sql.Open(seatasql.SeataXAMySQLDriver, dsn)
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
		"xa_two_phase_hold_ns":     xaConfig.TwoPhaseHoldTime,
		"xa_pool_max_open":         db.Stats().MaxOpenConnections,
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
	intentional := errors.New("owned original Go XA rollback decision")
	for index, direction := range []string{"commit", "rollback"} {
		id, initial := index+1, (index+1)*100
		var xid string
		globalErr := tm.WithGlobalTx(context.Background(), &tm.GtxConfig{Name: "go-xa-" + direction, Timeout: time.Minute, Propagation: tm.Required}, func(ctx context.Context) error {
			xid = tm.GetXID(ctx)
			check(xid != "", "missing original XID")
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
			check(count == 1, "original update count differs")
			if err = tx.Commit(); err != nil {
				return err
			}
			writeJSON(directory, direction+"-prepared.json", map[string]interface{}{"xid": xid, "resource": dsn, "id": id, "initial": initial, "pid": os.Getpid(), "direction": direction})
			wait(directory, direction+"-decision-release")
			if direction == "rollback" {
				return intentional
			}
			return nil
		})
		if direction == "commit" {
			must(globalErr)
		} else {
			check(errors.Is(globalErr, intentional), "original rollback error lost")
		}
		writeJSON(directory, direction+"-returned.json", map[string]interface{}{"xid": xid, "pid": os.Getpid(), "error": fmt.Sprint(globalErr)})
		wait(directory, direction+"-observation-release")
		reply, err := getty.GetGettyRemotingClient().SendSyncRequest(message.GlobalStatusRequest{AbstractGlobalEndRequest: message.AbstractGlobalEndRequest{Xid: xid}})
		must(err)
		status, ok := reply.(message.GlobalStatusResponse)
		expected, amount := 9, initial-7
		if direction == "rollback" {
			expected, amount = 11, initial
		}
		check(ok && status.ResultCode == message.ResultCodeSuccess && int(status.GlobalStatus) == expected, "original global status differs")
		var final, remaining int
		must(direct.QueryRow("SELECT amount FROM orders WHERE id=?", id).Scan(&final))
		must(direct.QueryRow("SELECT COUNT(*) FROM undo_log").Scan(&remaining))
		check(final == amount && remaining == 0, "original XA final state differs")
		writeJSON(directory, direction+"-finished.json", map[string]interface{}{"xid": xid, "status": expected, "final": final, "undo_remaining": remaining, "pid": os.Getpid(), "direction": direction})
		wait(directory, direction+"-final-release")
	}
	fmt.Println("GO_XA_INTEROP_VERIFIED")

}

func writeJSON(directory, name string, value interface{}) {
	raw, err := json.MarshalIndent(value, "", "  ")
	must(err)
	temporary := filepath.Join(directory, name+".tmp")
	must(os.WriteFile(temporary, raw, 0600))
	must(os.Rename(temporary, filepath.Join(directory, name)))
}
