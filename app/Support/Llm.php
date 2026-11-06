<?php

namespace App\Support;

/**
 * AI settings as the API sees them (read from config, so they survive `config:cache`). Keys never leave
 * this class: callers get "configured" flags only.
 */
class Llm
{
    public static function mode(): string
    {
        $mode = strtolower((string) config('services.llm.mode', 'off'));

        return in_array($mode, ['off', 'api', 'local'], true) ? $mode : 'off';
    }

    /** @return list<array{name: string, label: string, configured: bool, model: string}> */
    public static function providers(): array
    {
        return [
            ['name' => 'groq', 'label' => 'Groq (free tier)', 'configured' => filled(config('services.llm.groq.key')), 'model' => (string) config('services.llm.groq.model')],
            ['name' => 'gemini', 'label' => 'Google Gemini (free tier)', 'configured' => filled(config('services.llm.gemini.key')), 'model' => (string) config('services.llm.gemini.model')],
            ['name' => 'local', 'label' => 'Local model (Ollama / llama.cpp)', 'configured' => filled(config('services.llm.local.url')), 'model' => (string) config('services.llm.local.model')],
        ];
    }

    public static function ready(): bool
    {
        $configured = collect(self::providers())->where('configured', true)->pluck('name');

        return match (self::mode()) {
            'api' => $configured->intersect(['groq', 'gemini'])->isNotEmpty(),
            'local' => $configured->contains('local'),
            default => false,
        };
    }
}
