CREATE OR REPLACE FUNCTION public.helix_quote_amounts(
    base_pence bigint,
    extra_sqm  integer,
    rate_pence bigint,
    vat_bps    integer
)
RETURNS TABLE (net_pence bigint, vat_pence bigint, gross_pence bigint)
LANGUAGE plpgsql
IMMUTABLE
PARALLEL SAFE
SET search_path = pg_catalog, pg_temp
AS $fn$
DECLARE
    c_bigint_max CONSTANT numeric := 9223372036854775807;
    v_net   numeric;
    v_vat   numeric;
    v_gross numeric;
BEGIN
    -- Input validation (SQLSTATE 22004 null, 22023 invalid value)
    IF base_pence IS NULL OR extra_sqm IS NULL
       OR rate_pence IS NULL OR vat_bps IS NULL THEN
        RAISE EXCEPTION 'helix_quote_amounts: arguments must not be null'
            USING ERRCODE = '22004';
    END IF;

    IF base_pence < 0 OR extra_sqm < 0 OR rate_pence < 0 OR vat_bps < 0 THEN
        RAISE EXCEPTION 'helix_quote_amounts: arguments must not be negative'
            USING ERRCODE = '22023';
    END IF;

    IF vat_bps > 10000 THEN
        RAISE EXCEPTION 'helix_quote_amounts: vat_bps must be 10000 or less'
            USING ERRCODE = '22023';
    END IF;

    IF extra_sqm > 2000 THEN
        RAISE EXCEPTION 'helix_quote_amounts: extra_sqm must be 2000 or less'
            USING ERRCODE = '22023';
    END IF;

    -- Exact arithmetic in numeric; range-checked before casting back to bigint
    v_net := base_pence::numeric + extra_sqm::numeric * rate_pence::numeric;
    IF v_net > c_bigint_max THEN
        RAISE EXCEPTION 'helix_quote_amounts: net amount overflows bigint'
            USING ERRCODE = '22003';
    END IF;

    -- Half up: all values are non-negative, so round() (half away from zero) is half up
    v_vat := div(v_net * vat_bps::numeric + 5000, 10000);

    v_gross := v_net + v_vat;
    IF v_gross > c_bigint_max THEN
        RAISE EXCEPTION 'helix_quote_amounts: gross amount overflows bigint'
            USING ERRCODE = '22003';
    END IF;

    RETURN QUERY SELECT v_net::bigint, v_vat::bigint, v_gross::bigint;
END;
$fn$;

