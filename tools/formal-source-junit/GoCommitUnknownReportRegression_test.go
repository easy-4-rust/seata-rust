// Copyright 2026 Seata-Rust contributors. Licensed under the Apache License, Version 2.0.
package sql

import (
	"context"
	"errors"
	"testing"

	"github.com/golang/mock/gomock"
	"seata.apache.org/seata-go/v2/pkg/datasource/sql/mock"
	"seata.apache.org/seata-go/v2/pkg/datasource/sql/types"
	"seata.apache.org/seata-go/v2/pkg/protocol/branch"
	"seata.apache.org/seata-go/v2/pkg/rm"
)

func TestOwnedUnknownCommitDoesNotClaimPhaseOneFailed(t *testing.T) {
	CleanTxHooks()
	t.Cleanup(CleanTxHooks)
	ctrl := gomock.NewController(t)
	manager := newATCommitTestManager(t, ctrl)
	reports := 0
	manager.EXPECT().BranchReport(gomock.Any(), gomock.Any()).AnyTimes().DoAndReturn(func(_ context.Context, param rm.BranchReportParam) error {
		reports++
		return nil
	})
	ctx := newATCommitFailureContext(types.DBTypeMySQL)
	ctx.BranchID = 123
	conn := &Conn{}
	cause := errors.New("owned COMMIT OK lost")
	err := (&ATTx{tx: &Tx{conn: conn, tranCtx: ctx}}).finishCommitFailure(localCommitInvoked, cause)
	var commitErr *atCommitError
	if !errors.As(err, &commitErr) || commitErr.outcome != atCommitOutcomeCommitUnknown || !errors.Is(err, cause) || conn.IsValid() || ctx.BranchID != 123 {
		t.Fatal("unknown COMMIT lost its outcome, cause, invalidation or registered identity")
	}
	if reports != 0 {
		t.Fatal("unknown COMMIT was reported as definite PhaseOneFailed")
	}
}

func TestOwnedDefinitePreCommitFailureStillReports(t *testing.T) {
	CleanTxHooks()
	t.Cleanup(CleanTxHooks)
	ctrl := gomock.NewController(t)
	manager := newATCommitTestManager(t, ctrl)
	reports := 0
	manager.EXPECT().BranchReport(gomock.Any(), gomock.Any()).Times(1).DoAndReturn(func(_ context.Context, param rm.BranchReportParam) error {
		if param.Status != branch.BranchStatusPhaseoneFailed {
			t.Fatal("definite rollback changed original failure report")
		}
		reports++
		return nil
	})
	local := mock.NewMockTestDriverTx(ctrl)
	local.EXPECT().Rollback().Times(1).Return(nil)
	ctx := newATCommitFailureContext(types.DBTypeMySQL)
	ctx.BranchID = 123
	conn := &Conn{}
	cause := errors.New("owned definite precommit failure")
	err := (&ATTx{tx: &Tx{conn: conn, tranCtx: ctx, target: local}}).finishCommitFailure(localCommitNotStarted, cause)
	var commitErr *atCommitError
	if !errors.As(err, &commitErr) || commitErr.outcome != atCommitOutcomeRolledBack || !errors.Is(err, cause) || reports != 1 {
		t.Fatal("definite rollback was not reported with the original error")
	}
}
