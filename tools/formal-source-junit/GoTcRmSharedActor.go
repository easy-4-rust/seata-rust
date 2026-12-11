// Copyright 2026 Seata-Rust contributors. Licensed under the Apache License, Version 2.0.
package main

import (
	"context"
	"database/sql"
	"encoding/json"
	"flag"
	"fmt"
	"os"
	"path/filepath"
	"time"

	seatasql "seata.apache.org/seata-go/v2/pkg/datasource/sql"
	"seata.apache.org/seata-go/v2/pkg/datasource/sql/undo"
	"seata.apache.org/seata-go/v2/pkg/discovery"
	"seata.apache.org/seata-go/v2/pkg/remoting"
	"seata.apache.org/seata-go/v2/pkg/remoting/config"
	getty "seata.apache.org/seata-go/v2/pkg/remoting/getty"
	"seata.apache.org/seata-go/v2/pkg/remoting/loadbalance"
	client "seata.apache.org/seata-go/v2/pkg/remoting/processor/client"
	"seata.apache.org/seata-go/v2/pkg/rm"
	rmgetty "seata.apache.org/seata-go/v2/pkg/rm/remoting/getty"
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
	deadline := time.Now().Add(10 * time.Second)
	for {
		if _, err := os.Stat(filepath.Join(directory, marker)); err == nil {
			return
		}
		check(time.Now().Before(deadline), "original registration observation timed out: "+marker)
		time.Sleep(20 * time.Millisecond)
	}
}

func main() {
	check(len(os.Args) == 4, "endpoint, owned runtime directory and MySQL DSN required")
	endpoint, directory, dsn := os.Args[1], os.Args[2], os.Args[3]
	volume := filepath.VolumeName(directory)
	check(volume == "D:" || volume == "E:", "runtime must stay on D/E")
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
	ctx, cancel := context.WithTimeout(context.Background(), 5*time.Second)
	defer cancel()
	must(db.PingContext(ctx))
	var value int
	must(db.QueryRowContext(ctx, "SELECT value FROM probe WHERE id=1").Scan(&value))
	check(value == 100, "original AT driver read changed initial value")
	must(os.WriteFile(filepath.Join(directory, "shared-read.json"), []byte(`{"value":100,"actual_original_at_driver":true}`), 0600))
	fmt.Println("ORIGINAL_GO_SHARED_IDENTITY_REGISTRATION_AND_DRIVER_READ_VERIFIED")
}
