-- A tiny Formula 1 database for the tests.
CREATE TABLE drivers (driverid integer PRIMARY KEY, forename text, surname text, nationality text);
CREATE TABLE races (raceid integer PRIMARY KEY, year integer, name text);
CREATE TABLE results (
    resultid integer PRIMARY KEY,
    raceid integer REFERENCES races (raceid),
    driverid integer REFERENCES drivers (driverid),
    "position" integer,
    points numeric
);
INSERT INTO drivers VALUES
    (1, 'Lewis', 'Hamilton', 'British'), (2, 'Felipe', 'Massa', 'Brazilian'), (3, 'Jenson', 'Button', 'British');
INSERT INTO races VALUES
    (1, 2008, 'Australian Grand Prix'), (2, 2008, 'Brazilian Grand Prix'),
    (3, 2009, 'Australian Grand Prix'), (4, 2009, 'Malaysian Grand Prix');
INSERT INTO results VALUES
    (1, 1, 1, 1, 10), (2, 1, 2, 2, 8), (3, 2, 2, 1, 10), (4, 2, 1, 5, 4),
    (5, 3, 3, 1, 10), (6, 3, 1, 2, 8), (7, 4, 3, 1, 5), (8, 4, 2, 9, 0);
