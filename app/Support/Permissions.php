<?php

namespace App\Support;

/**
 * Role → permission map. Single source of truth for RBAC (spec §13).
 * Every API route must be gated by one of these in the same commit that adds it.
 */
final class Permissions
{
    public const ROLES = ['owner', 'admin', 'member', 'viewer'];

    public const ALL = [
        'searches.run', 'searches.view',
        'leads.view', 'leads.edit', 'leads.delete',
        'exports.run', 'profiles.manage',
        'compliance.manage', 'settings.manage',
    ];

    private const VIEWER = ['searches.view', 'leads.view'];

    private const MEMBER = [...self::VIEWER, 'searches.run', 'leads.edit', 'exports.run'];

    private const ADMIN = [...self::MEMBER, 'leads.delete', 'profiles.manage', 'compliance.manage'];

    public const MAP = [
        'viewer' => self::VIEWER,
        'member' => self::MEMBER,
        'admin' => self::ADMIN,
        'owner' => self::ALL,
    ];

    /** @return list<string> */
    public static function forRole(?string $role): array
    {
        return $role === null ? [] : (self::MAP[$role] ?? []);
    }
}
