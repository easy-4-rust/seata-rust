// Copyright 2026 Seata-Rust contributors. Licensed under the Apache License, Version 2.0.
package getty

import (
	"context"
	"encoding/binary"
	"flag"
	"io"
	"net"
	"os"
	"os/exec"
	"path/filepath"
	"testing"
	"time"

	"seata.apache.org/seata-go/v2/pkg/discovery"
	"seata.apache.org/seata-go/v2/pkg/protocol/codec"
	"seata.apache.org/seata-go/v2/pkg/remoting/config"
	"seata.apache.org/seata-go/v2/pkg/remoting/loadbalance"
	"seata.apache.org/seata-go/v2/pkg/util/log"
)

func TestOwnedEOFRecreatesStillAvailableEndpoint(t *testing.T) {
	// 原 SDK 使用全局 singleton；在独立测试进程内运行真实网络，避免污染其他单测。
	if os.Getenv("SEATA_OWNED_EOF_CHILD") != "1" {
		executable, err := os.Executable()
		if err != nil {
			t.Fatal(err)
		}
		ctx, cancel := context.WithTimeout(context.Background(), 15*time.Second)
		defer cancel()
		child := exec.CommandContext(ctx, executable, "-test.run=^TestOwnedEOFRecreatesStillAvailableEndpoint$", "-test.timeout=12s")
		child.Env = append(os.Environ(), "SEATA_OWNED_EOF_CHILD=1")
		if output, err := child.CombinedOutput(); err != nil {
			t.Fatalf("isolated EOF regression failed: %v\n%s", err, output)
		}
		return
	}
	log.InitWithOption(filepath.Join("logs", "owned-eof.log"), log.InfoLevel)
	config.InitTransportConfig(&config.TransportConfig{Protocol: "seata"})
	codec.Init()
	loadbalance.InitLoadBalanceConfig(loadbalance.Config{Type: "RandomLoadBalance", VirtualNodes: 10})
	listener, err := net.Listen("tcp", "127.0.0.1:0")
	if err != nil {
		t.Fatal(err)
	}
	defer listener.Close()
	var cfg config.Config
	flags := flag.NewFlagSet("owned-eof", flag.ContinueOnError)
	cfg.RegisterFlagsWithPrefix("getty", flags)
	if err := flags.Parse(nil); err != nil {
		t.Fatal(err)
	}
	cfg.ReconnectInterval = int(20 * time.Millisecond)
	cfg.SessionConfig.CronPeriod = 250 * time.Millisecond
	cfg.SessionConfig.WaitTimeout = 100 * time.Millisecond
	cfg.SessionConfig.MaxMsgLen = 65536
	manager := &SessionManager{gettyConf: &cfg, seataConfig: &config.SeataConfig{ApplicationID: "owned-eof", TxServiceGroup: "owned-group"}}
	instance := &discovery.ServiceInstance{Addr: "127.0.0.1", Port: listener.Addr().(*net.TCPAddr).Port}
	address := serverAddress(instance)
	manager.replaceServerAddressSnapshot(map[string]*discovery.ServiceInstance{address: instance})
	sessionManager = manager
	defer func() {
		manager.replaceServerAddressSnapshot(map[string]*discovery.ServiceInstance{})
		manager.releaseServerAddress(address)
	}()
	second := make(chan net.Conn, 1)
	problem := make(chan error, 1)
	go func() {
		first, err := listener.Accept()
		if err != nil {
			problem <- err
			return
		}
		first.SetReadDeadline(time.Now().Add(3 * time.Second))
		prefix := make([]byte, 7)
		if _, err = io.ReadFull(first, prefix); err != nil {
			first.Close()
			problem <- err
			return
		}
		length := int(binary.BigEndian.Uint32(prefix[3:7]))
		if length < 16 || length > 65536 {
			first.Close()
			problem <- io.ErrUnexpectedEOF
			return
		}
		if _, err = io.CopyN(io.Discard, first, int64(length-7)); err != nil {
			first.Close()
			problem <- err
			return
		}
		// 等待初次建连循环在池已满时退出；避免 EOF 恰逢首次循环而假通过。
		// 同时保持接收缓冲为空，正常 Close 产生 EOF，不改为 RST。
		time.Sleep(200 * time.Millisecond)
		first.Close()
		connection, err := listener.Accept()
		if err != nil {
			problem <- err
			return
		}
		second <- connection
	}()
	manager.ensureServerClient(instance)
	select {
	case connection := <-second:
		defer connection.Close()
	case err := <-problem:
		t.Fatal(err)
	case <-time.After(4 * time.Second):
		t.Fatal("closed EOF endpoint was not recreated while it remained registered")
	}
}
