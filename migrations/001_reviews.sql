CREATE TABLE IF NOT EXISTS reviewgate_decisions (
    scope text NOT NULL,
    ticket text NOT NULL,
    prediction smallint NOT NULL CHECK (prediction IN (0, 1)),
    decision smallint NOT NULL CHECK (decision IN (0, 1)),
    threshold smallint NOT NULL CHECK (threshold BETWEEN 50 AND 99),
    confidence double precision NOT NULL CHECK (confidence BETWEEN 0.5 AND 1),
    note varchar(160) NOT NULL,
    recorded_at text NOT NULL,
    PRIMARY KEY (scope, ticket)
);
