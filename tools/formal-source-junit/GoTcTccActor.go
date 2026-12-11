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

	_ "github.com/go-sql-driver/mysql"
	"seata.apache.org/seata-go/v2/pkg/discovery"
	"seata.apache.org/seata-go/v2/pkg/protocol/message"
	"seata.apache.org/seata-go/v2/pkg/remoting"
	"seata.apache.org/seata-go/v2/pkg/remoting/config"
	getty "seata.apache.org/seata-go/v2/pkg/remoting/getty"
	"seata.apache.org/seata-go/v2/pkg/remoting/loadbalance"
	client "seata.apache.org/seata-go/v2/pkg/remoting/processor/client"
	"seata.apache.org/seata-go/v2/pkg/rm"
	rmgetty "seata.apache.org/seata-go/v2/pkg/rm/remoting/getty"
	"seata.apache.org/seata-go/v2/pkg/rm/tcc"
	"seata.apache.org/seata-go/v2/pkg/rm/tcc/fence"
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

type OrderParams struct {
	Id        int    `tccParam:"id"`
	Amount    int    `tccParam:"amount"`
	Direction string `tccParam:"direction"`
	Marker    string `tccParam:"marker"`
}
type OrderAction struct {
	db        *sql.DB
	directory string
}

func (a *OrderAction) GetActionName() string { return "go-tcc-order-action" }
func number(v interface{}) int {
	if n, ok := v.(int); ok {
		return n
	}
	n, ok := v.(float64)
	check(ok && n == float64(int(n)), "invalid decoded number")
	return int(n)
}
func (a *OrderAction) apply(ctx context.Context, phase string, delta int) (bool, error) {
	bac := tm.GetBusinessActionContext(ctx)
	check(bac != nil && bac.Xid != "" && bac.BranchId > 0 && bac.ActionName == a.GetActionName(), "original TCC identity differs")
	id := number(bac.ActionContext["id"])
	check((id == 1 || id == 2) && number(bac.ActionContext["amount"]) == 7 && bac.ActionContext["marker"] == "原始TCC参数", "original TCC parameter differs")
	if phase != "try" {
		check(bac.ActionContext["receipt"] == "原始TCC回执", "updated original TCC context lost")
	}
	tx, err := a.db.BeginTx(ctx, nil)
	if err != nil {
		return false, err
	}
	defer tx.Rollback()
	err = fence.WithFence(ctx, tx, func() error {
		_, err := tx.ExecContext(ctx, "INSERT INTO tcc_actions(xid,branch_id,phase,order_id,amount_delta) VALUES(?,?,?,?,?)", bac.Xid, bac.BranchId, phase, id, delta)
		if err != nil {
			return err
		}
		if delta != 0 {
			result, err := tx.ExecContext(ctx, "UPDATE orders SET amount=amount+? WHERE id=?", delta, id)
			if err != nil {
				return err
			}
			n, err := result.RowsAffected()
			if err != nil {
				return err
			}
			check(n == 1, "TCC business affected rows differ")
		}
		return nil
	})
	if err != nil {
		return false, err
	}
	if err = tx.Commit(); err != nil {
		return false, err
	}
	if phase == "try" {
		bac.ActionContext["receipt"] = "原始TCC回执"
	}
	direction, ok := bac.ActionContext["direction"].(string)
	check(ok, "missing original direction")
	writeJSON(a.directory, direction+"-"+phase+"-context.json", map[string]interface{}{"xid": bac.Xid, "branch_id": bac.BranchId, "action_name": bac.ActionName, "action_context": bac.ActionContext, "pid": os.Getpid()})
	return true, nil
}
func (a *OrderAction) Prepare(ctx context.Context, params interface{}) (bool, error) {
	return a.apply(ctx, "try", -7)
}
func (a *OrderAction) Commit(ctx context.Context, bac *tm.BusinessActionContext) (bool, error) {
	check(bac == tm.GetBusinessActionContext(ctx), "original commit context differs")
	return a.apply(ctx, "confirm", 0)
}
func (a *OrderAction) Rollback(ctx context.Context, bac *tm.BusinessActionContext) (bool, error) {
	check(bac == tm.GetBusinessActionContext(ctx), "original cancel context differs")
	return a.apply(ctx, "cancel", 7)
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
	fenceConfig := fence.Config{Enable: true, Url: dsn, LogTableName: "tcc_fence_log", CleanPeriod: time.Hour}
	cfg.RegisterFlagsWithPrefix("getty", flags)
	rmConfig.RegisterFlagsWithPrefix("rm", flags)
	must(flags.Parse(nil))
	cfg.ReconnectInterval = int(time.Second)
	cfg.SessionConfig.CronPeriod = 250 * time.Millisecond
	cfg.SessionConfig.WaitTimeout = 100 * time.Millisecond
	cfg.SessionConfig.MaxMsgLen = 65536
	rm.InitRm(rm.RmConfig{Config: rmConfig, ApplicationID: "go-sdk", TxServiceGroup: "go_interop"})
	rm.SetRMRemotingInstance(&rmgetty.GettyRMRemoting{})
	remoting.RegisterSessionOpenHook(rm.GetRmCacheInstance().RegisterCachedResources)
	tcc.InitTCC(fenceConfig)
	tmConfig := tm.TmConfig{CommitRetryCount: 1, RollbackRetryCount: 1, DefaultGlobalTransactionTimeout: time.Minute}
	tm.InitTm(tmConfig)
	tm.SetGlobalTransactionManager(&transactiongetty.GettyGlobalTransactionManager{})
	getty.InitGetty(&cfg, &config.SeataConfig{ApplicationID: "go-sdk", TxServiceGroup: "go_interop"})
	wait(directory, "registration-verified")
	// 调用原 MySQL 业务连接；TCC代理负责随后资源登记。
	db, err := sql.Open("mysql", dsn)
	result := map[string]interface{}{"sql_open_returned_nil": err == nil, "database_opened": db != nil}
	if err != nil {
		result["error"] = err.Error()
	}
	raw, encodeErr := json.MarshalIndent(result, "", "  ")
	must(encodeErr)
	must(os.WriteFile(filepath.Join(directory, "open-result.json"), raw, 0600))
	must(err)
	defer db.Close()
	service := &OrderAction{db: db, directory: directory}
	proxy, err := tcc.NewTCCServiceProxy(service)
	must(err)
	// 独立观察器须确认注册，原函数返回 nil 本身不能释放业务写入。
	wait(directory, "rm-observation-ready")
	observed, err := os.ReadFile(filepath.Join(directory, "rm-identified"))
	must(err)
	check(string(observed) == "true", "ORIGINAL_GO_RM_REGISTRATION_REJECTED_AFTER_SQL_OPEN_NIL")
	db.SetMaxOpenConns(1)
	writeJSON(directory, "sdk-profile.json", map[string]interface{}{
		"rm_report_success_config": rm.GetRmConfig().ReportSuccessEnable,
		"fence_enabled":            fenceConfig.Enable,
		"business_pool_max_open":   db.Stats().MaxOpenConnections,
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
	intentional := errors.New("owned original Go TCC rollback decision")
	for index, direction := range []string{"commit", "rollback"} {
		id, initial := index+1, (index+1)*100
		var xid string
		globalErr := tm.WithGlobalTx(context.Background(), &tm.GtxConfig{Name: "go-tcc-" + direction, Timeout: time.Minute, Propagation: tm.Required}, func(ctx context.Context) error {
			xid = tm.GetXID(ctx)
			check(xid != "", "missing original XID")
			result, err := proxy.Prepare(ctx, &OrderParams{Id: id, Amount: 7, Direction: direction, Marker: "原始TCC参数"})
			if err != nil {
				return err
			}
			check(result == true, "original TCC Try returned false")
			bac := tm.GetBusinessActionContext(ctx)
			writeJSON(directory, direction+"-prepared.json", map[string]interface{}{"xid": xid, "resource": service.GetActionName(), "id": id, "initial": initial, "pid": os.Getpid(), "direction": direction, "branch_id": bac.BranchId, "action_context": bac.ActionContext})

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
		check(final == amount && remaining == 0, "original TCC final state differs")
		writeJSON(directory, direction+"-finished.json", map[string]interface{}{"xid": xid, "status": expected, "final": final, "undo_remaining": remaining, "pid": os.Getpid(), "direction": direction})
		wait(directory, direction+"-final-release")
	}
	fmt.Println("GO_TCC_INTEROP_VERIFIED")

}

func writeJSON(directory, name string, value interface{}) {
	raw, err := json.MarshalIndent(value, "", "  ")
	must(err)
	temporary := filepath.Join(directory, name+".tmp")
	must(os.WriteFile(temporary, raw, 0600))
	must(os.Rename(temporary, filepath.Join(directory, name)))
}
