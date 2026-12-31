CREATE TABLE cases (
    id INTEGER PRIMARY KEY, event_id TEXT UNIQUE NOT NULL,
    source TEXT NOT NULL CHECK(source IN ('voice','email')),
    demo_patient TEXT NOT NULL, requested_slot TEXT NOT NULL,
    status TEXT NOT NULL DEFAULT 'pending' CHECK(status IN ('pending','approved','rejected')),
    created_at TEXT NOT NULL, created_by TEXT NOT NULL,
    decided_at TEXT, decided_by TEXT,
    CHECK((status = 'pending' AND decided_at IS NULL AND decided_by IS NULL)
        OR (status <> 'pending' AND decided_at IS NOT NULL AND decided_by IS NOT NULL))
);
CREATE UNIQUE INDEX one_booking_per_slot ON cases(requested_slot) WHERE status = 'approved';
CREATE TABLE audit (
    id INTEGER PRIMARY KEY, case_id INTEGER NOT NULL REFERENCES cases(id),
    action TEXT NOT NULL, occurred_at TEXT NOT NULL, actor TEXT NOT NULL
);
-- Audit events execute atomically in the same SQLite statement as the state change.
CREATE TRIGGER referral_audit AFTER INSERT ON cases BEGIN
    INSERT INTO audit(case_id,action,occurred_at,actor) VALUES(NEW.id,'referral_received',NEW.created_at,NEW.created_by);
    INSERT INTO audit(case_id,action,occurred_at,actor) VALUES(NEW.id,'staff_approval_requested',NEW.created_at,NEW.created_by);
END;
CREATE TRIGGER decision_audit AFTER UPDATE OF status ON cases
WHEN OLD.status = 'pending' AND NEW.status <> OLD.status BEGIN
    INSERT INTO audit(case_id,action,occurred_at,actor) VALUES(NEW.id,'staff_' || NEW.status,NEW.decided_at,NEW.decided_by);
    INSERT INTO audit(case_id,action,occurred_at,actor)
        SELECT NEW.id,'synthetic_slot_reserved',NEW.decided_at,NEW.decided_by WHERE NEW.status = 'approved';
END;
