// Copyright 2026 Seata-Rust contributors. Licensed under the Apache License, Version 2.0.
package getty

import (
	"sync"
	"sync/atomic"
	"testing"
	"time"

	getty "github.com/apache/dubbo-getty"
	"github.com/golang/mock/gomock"
	"seata.apache.org/seata-go/v2/pkg/discovery"
	"seata.apache.org/seata-go/v2/pkg/remoting/config"
	"seata.apache.org/seata-go/v2/pkg/remoting/mock"
)

type ownedEOFClient struct{ closed atomic.Bool }

func (c *ownedEOFClient) Close() { c.closed.Store(true) }

func ownedEOFManager(t *testing.T) (*SessionManager, *serverClientEntry, *ownedEOFClient, getty.Session, chan struct{}, *atomic.Int32) {
	t.Helper()
	ctrl := gomock.NewController(t)
	address := "127.0.0.1:18091"
	session := mock.NewMockTestSession(ctrl)
	session.EXPECT().RemoteAddr().Return(address).AnyTimes()
	session.EXPECT().IsClosed().Return(true).AnyTimes()
	old := &ownedEOFClient{}
	entry := &serverClientEntry{client: old}
	g := &SessionManager{sessionSize: 1}
	g.replaceServerAddressSnapshot(map[string]*discovery.ServiceInstance{address: {Addr: "127.0.0.1", Port: 18091}})
	g.serverClients.Store(address, entry)
	g.allSessions.Store(session, true)
	g.sessionOwners.Store(session, entry)
	group := &sync.Map{}
	group.Store(session, true)
	g.serverSessions.Store(address, group)
	started := make(chan struct{}, 4)
	count := &atomic.Int32{}
	g.startClient = func(instance *discovery.ServiceInstance) closeableClient {
		if serverAddress(instance) != address {
			t.Errorf("recreated a different endpoint: %s", serverAddress(instance))
		}
		count.Add(1)
		started <- struct{}{}
		return &ownedEOFClient{}
	}
	return g, entry, old, session, started, count
}

func TestOwnedEOFGuardsDuplicateCloseCreatesOneNewEntry(t *testing.T) {
	g, entry, old, session, started, count := ownedEOFManager(t)
	g.releaseSession(session)
	g.releaseSession(session)
	select {
	case <-started:
	case <-time.After(time.Second):
		t.Fatal("owned closed endpoint was not recreated")
	}
	g.reconnectClosedServerClient("127.0.0.1:18091", entry)
	current, ok := g.serverClients.Load("127.0.0.1:18091")
	if !ok || current == entry || !old.closed.Load() || count.Load() != 1 || atomic.LoadInt32(&g.sessionSize) != 0 {
		t.Fatal("duplicate close changed the new entry or session count")
	}
}
func TestOwnedEOFGuardsRemovedEndpointIsNotResurrected(t *testing.T) {
	g, entry, _, _, _, count := ownedEOFManager(t)
	g.replaceServerAddressSnapshot(map[string]*discovery.ServiceInstance{})
	g.reconnectClosedServerClient("127.0.0.1:18091", entry)
	if count.Load() != 0 {
		t.Fatal("removed endpoint was resurrected")
	}
}
func TestOwnedEOFGuardsOldEntryCannotRemoveNewClient(t *testing.T) {
	g, entry, _, _, _, count := ownedEOFManager(t)
	newClient := &ownedEOFClient{}
	newEntry := &serverClientEntry{client: newClient}
	g.serverClients.Store("127.0.0.1:18091", newEntry)
	g.reconnectClosedServerClient("127.0.0.1:18091", entry)
	current, _ := g.serverClients.Load("127.0.0.1:18091")
	if current != newEntry || newClient.closed.Load() || count.Load() != 0 {
		t.Fatal("old close replaced a newer client")
	}
}
func TestOwnedEOFGuardsLiveSameOwnerSessionIsPreserved(t *testing.T) {
	g, entry, old, _, _, count := ownedEOFManager(t)
	ctrl := gomock.NewController(t)
	live := mock.NewMockTestSession(ctrl)
	live.EXPECT().IsClosed().Return(false).AnyTimes()
	group, _ := g.serverSessions.Load("127.0.0.1:18091")
	group.(*sync.Map).Store(live, true)
	g.sessionOwners.Store(live, entry)
	g.reconnectClosedServerClient("127.0.0.1:18091", entry)
	if old.closed.Load() || count.Load() != 0 {
		t.Fatal("existing active replacement session was closed")
	}
}

func TestOwnedEOFGuardsReconnectHonorsConfiguredInterval(t *testing.T) {
	g, _, _, session, started, _ := ownedEOFManager(t)
	g.gettyConf = &config.Config{ReconnectInterval: int(200 * time.Millisecond)}
	g.releaseSession(session)
	select {
	case <-started:
		t.Fatal("EOF client recreation bypassed configured reconnect interval")
	case <-time.After(90 * time.Millisecond):
	}
	select {
	case <-started:
	case <-time.After(time.Second):
		t.Fatal("paced EOF reconnect never started")
	}
}

func TestOwnedEOFGuardsNonpositiveIntervalUsesGettyDefault(t *testing.T) {
	for _, interval := range []int{0, -1} {
		t.Run(map[bool]string{true: "zero", false: "negative"}[interval == 0], func(t *testing.T) {
			g, _, _, session, started, _ := ownedEOFManager(t)
			g.gettyConf = &config.Config{ReconnectInterval: interval}
			g.releaseSession(session)
			select {
			case <-started:
				t.Fatal("EOF recreation bypassed Getty default reconnect interval")
			case <-time.After(90 * time.Millisecond):
			}
			select {
			case <-started:
			case <-time.After(time.Second):
				t.Fatal("default paced EOF reconnect never started")
			}
		})
	}
}

func TestOwnedEOFGuardsRegistryRefreshPreservesCooldown(t *testing.T) {
	g, _, old, session, started, _ := ownedEOFManager(t)
	g.gettyConf = &config.Config{ReconnectInterval: int(250 * time.Millisecond)}
	g.releaseSession(session)
	deadline := time.Now().Add(time.Second)
	for !old.closed.Load() {
		if time.Now().After(deadline) {
			t.Fatal("closed session's client was not closed")
		}
		time.Sleep(time.Millisecond)
	}
	g.refreshServerList([]*discovery.ServiceInstance{{Addr: "127.0.0.1", Port: 18091}})
	select {
	case <-started:
		t.Fatal("registry refresh bypassed EOF reconnect cooldown")
	case <-time.After(90 * time.Millisecond):
	}
	select {
	case <-started:
	case <-time.After(time.Second):
		t.Fatal("cooldown ended without reconnect")
	}
}

func TestOwnedEOFGuardsClosedOwnerCannotRegisterLateSession(t *testing.T) {
	g, entry, _, _, _, _ := ownedEOFManager(t)
	entry.Close()
	ctrl := gomock.NewController(t)
	late := mock.NewMockTestSession(ctrl)
	late.EXPECT().RemoteAddr().Return("127.0.0.1:18091").AnyTimes()
	late.EXPECT().Close().Times(1)
	g.sessionOwners.Store(late, entry)
	g.registerSession(late)
	if _, registered := g.allSessions.Load(late); registered || atomic.LoadInt32(&g.sessionSize) != 1 {
		t.Fatal("closed owner's late session was registered during cooldown")
	}
}
