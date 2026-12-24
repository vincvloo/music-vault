-- Devices are added by scanning a code shown on the PC: there is no PIN any more.
DELETE FROM settings WHERE key = 'pin_hash';
