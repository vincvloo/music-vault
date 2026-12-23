-- The local AI (Ollama) was never built and is no longer planned.
DELETE FROM settings WHERE key = 'ai_provider';
