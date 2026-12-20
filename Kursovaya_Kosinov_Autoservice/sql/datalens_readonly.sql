-- Run as database owner after scripts/init_db.py.
-- DataLens receives access only to aggregated, non-personal views.
CREATE ROLE datalens_reader LOGIN PASSWORD 'REPLACE_WITH_READ_ONLY_PASSWORD';
GRANT CONNECT ON DATABASE autoservice TO datalens_reader;
GRANT USAGE ON SCHEMA public TO datalens_reader;

CREATE OR REPLACE VIEW public.datalens_request_status AS
SELECT status, COUNT(*) AS request_count
FROM public.service_requests
GROUP BY status;

CREATE OR REPLACE VIEW public.datalens_monthly_requests AS
SELECT date_trunc('month', requested_at)::date AS month,
       COUNT(*) AS request_count
FROM public.service_requests
GROUP BY date_trunc('month', requested_at)
ORDER BY month;

CREATE OR REPLACE VIEW public.datalens_vehicle_fleet AS
SELECT make, model, year, COUNT(*) AS vehicle_count
FROM public.vehicles
GROUP BY make, model, year;

GRANT SELECT ON public.datalens_request_status,
                public.datalens_monthly_requests,
                public.datalens_vehicle_fleet
TO datalens_reader;
-- No SELECT grant is made on users or raw vehicles; encrypted phone/VIN columns
-- are never exposed to the DataLens account.
