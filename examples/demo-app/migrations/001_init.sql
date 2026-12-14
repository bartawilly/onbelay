-- Forward-only. Never edit an applied migration; add the next number instead.
CREATE TABLE groups (
    id   INTEGER PRIMARY KEY,
    name TEXT NOT NULL,
    key  TEXT NOT NULL UNIQUE
);

CREATE TABLE members (
    id       INTEGER PRIMARY KEY,
    group_id INTEGER NOT NULL REFERENCES groups(id),
    name     TEXT NOT NULL
);

CREATE TABLE bills (
    id          INTEGER PRIMARY KEY,
    group_id    INTEGER NOT NULL REFERENCES groups(id),
    payer_id    INTEGER NOT NULL REFERENCES members(id),
    description TEXT NOT NULL,
    total_cents INTEGER NOT NULL CHECK (typeof(total_cents) = 'integer' AND total_cents > 0)
);

CREATE TABLE shares (
    bill_id   INTEGER NOT NULL REFERENCES bills(id),
    member_id INTEGER NOT NULL REFERENCES members(id),
    cents     INTEGER NOT NULL CHECK (typeof(cents) = 'integer' AND cents >= 0),
    PRIMARY KEY (bill_id, member_id)
);
