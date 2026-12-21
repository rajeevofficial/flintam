-- Flint's fingerprints are 16 hex digits; allow 16 to 64.
alter table public.systems drop constraint systems_fingerprint_check;
alter table public.systems add constraint systems_fingerprint_check check (fingerprint ~ '^[0-9a-f]{16,64}$');
