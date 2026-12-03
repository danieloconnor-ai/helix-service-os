-- Executable assertions (fictional cases). Raises an exception on the first failure.
DO $test$
DECLARE
    c        record;
    r        record;
    v_failed boolean;
    v_state  text;
BEGIN
    -- Accepted inputs: label, base, sqm, rate, bps, expected net, vat, gross
    FOR c IN
        SELECT * FROM (VALUES
            ('typical'::text,        10000::bigint, 10, 500::bigint, 2000, 15000::bigint, 3000::bigint, 18000::bigint),
            ('all zero',             0::bigint,     0,   0::bigint,  0,    0::bigint,     0::bigint,    0::bigint),
            ('bps zero',             12345::bigint, 0,   0::bigint,  0,    12345::bigint, 0::bigint,    12345::bigint),
            ('bps max 10000',        100::bigint,   0,   0::bigint,  10000, 100::bigint,  100::bigint,  200::bigint),
            ('sqm max 2000',         0::bigint,     2000, 3::bigint, 0,    6000::bigint,  0::bigint,    6000::bigint),
            ('half rounds up',       1::bigint,     0,   0::bigint,  5000, 1::bigint,     1::bigint,    2::bigint),
            ('below half down',      1::bigint,     0,   0::bigint,  4999, 1::bigint,     0::bigint,    1::bigint),
            ('above half up',        1::bigint,     0,   0::bigint,  5001, 1::bigint,     1::bigint,    2::bigint),
            ('1.25 rounds down',     10::bigint,    0,   0::bigint,  1250, 10::bigint,    1::bigint,    11::bigint),
            ('3.75 rounds up',       30::bigint,    0,   0::bigint,  1250, 30::bigint,    4::bigint,    34::bigint),
            ('net at bigint max',    9223372036854775807::bigint, 0, 0::bigint, 0,
                                     9223372036854775807::bigint, 0::bigint, 9223372036854775807::bigint),
            ('rate max, 1 sqm',      0::bigint,     1, 9223372036854775807::bigint, 0,
                                     9223372036854775807::bigint, 0::bigint, 9223372036854775807::bigint)
        ) AS t(label, b, s, r, v, e_net, e_vat, e_gross)
    LOOP
        SELECT * INTO r FROM public.helix_quote_amounts(c.b, c.s, c.r, c.v);
        IF r.net_pence IS DISTINCT FROM c.e_net
           OR r.vat_pence IS DISTINCT FROM c.e_vat
           OR r.gross_pence IS DISTINCT FROM c.e_gross THEN
            RAISE EXCEPTION 'FAIL (%): expected %/%/% got %/%/%', c.label,
                c.e_net, c.e_vat, c.e_gross, r.net_pence, r.vat_pence, r.gross_pence;
        END IF;
    END LOOP;

    -- Rejected inputs: label, base, sqm, rate, bps, expected SQLSTATE
    FOR c IN
        SELECT * FROM (VALUES
            ('null base'::text,   NULL::bigint, 1,           1::bigint,   1,           '22004'::text),
            ('null sqm',          1::bigint,    NULL::integer, 1::bigint,   1,           '22004'),
            ('null rate',         1::bigint,    1,           NULL::bigint,  1,           '22004'),
            ('null bps',          1::bigint,    1,           1::bigint,   NULL::integer, '22004'),
            ('negative base',     (-1)::bigint, 1,           1::bigint,   1,           '22023'),
            ('negative sqm',      1::bigint,    -1,          1::bigint,   1,           '22023'),
            ('negative rate',     1::bigint,    1,           (-1)::bigint, 1,          '22023'),
            ('negative bps',      1::bigint,    1,           1::bigint,   -1,          '22023'),
            ('bps 10001',         1::bigint,    1,           1::bigint,   10001,       '22023'),
            ('sqm 2001',          1::bigint,    2001,        1::bigint,   1,           '22023'),
            ('net overflow +1',   9223372036854775807::bigint, 1, 1::bigint, 0,        '22003'),
            ('rate max, 2 sqm',   0::bigint,    2,           9223372036854775807::bigint, 0, '22003'),
            ('gross-only overflow', 9223372036854775807::bigint, 0, 0::bigint, 1,      '22003')
        ) AS t(label, b, s, r, v, e_state)
    LOOP
        v_failed := false;
        v_state  := NULL;
        BEGIN
            PERFORM public.helix_quote_amounts(c.b, c.s, c.r, c.v);
            v_failed := true;  -- reached only if no error was raised
        EXCEPTION WHEN OTHERS THEN
            GET STACKED DIAGNOSTICS v_state = RETURNED_SQLSTATE;
        END;
        IF v_failed THEN
            RAISE EXCEPTION 'FAIL (%): input was accepted but should be rejected', c.label;
        END IF;
        IF v_state IS DISTINCT FROM c.e_state THEN
            RAISE EXCEPTION 'FAIL (%): expected SQLSTATE % got %', c.label, c.e_state, v_state;
        END IF;
    END LOOP;

    RAISE NOTICE 'helix_quote_amounts: all assertions passed';
END;
$test$;
