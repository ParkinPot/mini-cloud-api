CREATE TABLE IF NOT EXISTS operations (
    id            BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    vmid          INTEGER     NOT NULL,
    action        TEXT        NOT NULL CHECK (action IN ('start', 'stop')),
    requested_by  TEXT        NOT NULL,
    requested_at  TIMESTAMPTZ NOT NULL DEFAULT now(),
    status        TEXT        NOT NULL DEFAULT 'pending'
                              CHECK (status IN ('pending', 'accepted', 'failed')),
    proxmox_upid  TEXT,
    duration_ms   INTEGER,
    error         TEXT
);

-- Serves "history of one VM, newest first" without a sort.
CREATE INDEX IF NOT EXISTS operations_vmid_requested_at_idx
    ON operations (vmid, requested_at DESC);
