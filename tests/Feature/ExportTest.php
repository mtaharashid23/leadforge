<?php

namespace Tests\Feature;

use Illuminate\Foundation\Testing\RefreshDatabase;
use Tests\Concerns\CreatesLeads;
use Tests\Concerns\CreatesWorkspaceUsers;
use Tests\TestCase;

class ExportTest extends TestCase
{
    use CreatesLeads, CreatesWorkspaceUsers, RefreshDatabase;

    public function test_csv_export_has_header_rows_and_excludes_suppressed(): void
    {
        $owner = $this->makeUser('owner');
        $search = $this->leadsSearchFor($owner);
        $this->makeBusiness($search, ['name' => 'Smile Dental', 'domain' => 'smile.pk', 'website' => 'https://smile.pk', 'email' => 'info@smile.pk'], [['email', 'info@smile.pk']]);
        $hidden = $this->makeBusiness($search, ['name' => 'Do Not Contact', 'domain' => 'dnc.pk']);
        $this->actingAs($owner)->spa()->postJson("/api/v1/leads/{$hidden->id}/suppress")->assertOk();

        $res = $this->actingAs($owner)->spa()->get("/api/v1/searches/{$search->id}/export?format=csv");

        $res->assertOk();
        $this->assertStringContainsString('text/csv', $res->headers->get('Content-Type'));
        $csv = $res->streamedContent();
        $this->assertStringStartsWith("\u{FEFF}Name,", $csv);
        $this->assertStringContainsString('Smile Dental', $csv);
        $this->assertStringContainsString('info@smile.pk', $csv);
        $this->assertStringNotContainsString('Do Not Contact', $csv);
    }

    public function test_csv_neutralises_formula_injection(): void
    {
        $owner = $this->makeUser('owner');
        $search = $this->leadsSearchFor($owner);
        $this->makeBusiness($search, ['name' => '=HYPERLINK("http://evil")']);

        $csv = $this->actingAs($owner)->spa()->get("/api/v1/searches/{$search->id}/export?format=csv")->streamedContent();

        $this->assertStringContainsString("'=HYPERLINK", $csv);
    }

    public function test_phone_numbers_are_not_prefixed_and_suppressed_contacts_are_dropped(): void
    {
        $owner = $this->makeUser('owner');
        $search = $this->leadsSearchFor($owner);
        $this->makeBusiness($search, ['name' => 'Two Mails', 'phone_e164' => '+923001234567'], [['email', 'keep@two.pk'], ['email', 'gone@two.pk']]);
        $other = $this->makeBusiness($search, ['name' => 'Other', 'domain' => 'other.pk', 'email' => 'gone@two.pk']);
        $this->actingAs($owner)->spa()->postJson("/api/v1/leads/{$other->id}/suppress")->assertOk();

        $csv = $this->actingAs($owner)->spa()->get("/api/v1/searches/{$search->id}/export?format=csv")->streamedContent();

        $this->assertStringContainsString(',+923001234567,', $csv);
        $this->assertStringNotContainsString("'+92", $csv);
        $this->assertStringContainsString('keep@two.pk', $csv);
        $this->assertStringNotContainsString('gone@two.pk', $csv);
    }

    public function test_xlsx_export_is_a_zip(): void
    {
        $owner = $this->makeUser('owner');
        $search = $this->leadsSearchFor($owner);
        $this->makeBusiness($search);

        $res = $this->actingAs($owner)->spa()->get("/api/v1/searches/{$search->id}/export?format=xlsx");

        $res->assertOk();
        $this->assertStringStartsWith('PK', $res->streamedContent());
    }

    public function test_export_requires_permission(): void
    {
        $owner = $this->makeUser('owner');
        $search = $this->leadsSearchFor($owner);
        $viewer = $this->makeUser('viewer', \App\Models\Workspace::find($owner->current_workspace_id));

        $this->actingAs($viewer)->spa()->get("/api/v1/searches/{$search->id}/export?format=csv")->assertForbidden();
    }

    public function test_export_rejects_unknown_format(): void
    {
        $owner = $this->makeUser('owner');
        $search = $this->leadsSearchFor($owner);

        $this->actingAs($owner)->spa()->getJson("/api/v1/searches/{$search->id}/export?format=pdf")->assertStatus(422);
    }

    public function test_export_separates_guessed_emails_and_drops_invalid_ones(): void
    {
        $owner = $this->makeUser('owner');
        $search = $this->leadsSearchFor($owner);
        $this->makeBusiness($search, ['name' => 'Verified Dental', 'email' => 'hello@vd.pk', 'email_verdict' => 'likely_valid',
            'phone_e164' => '+923001234567', 'phone_verdict' => 'verified', 'tier' => 'promising'], [
                ['email', 'hello@vd.pk', ['verdict' => 'likely_valid']],
                ['email', 'old@gone.pk', ['verdict' => 'invalid']],
                ['email', 'info@vd.pk', ['origin' => 'guessed', 'verdict' => 'risky']],
            ]);

        $csv = $this->actingAs($owner)->spa()->get("/api/v1/searches/{$search->id}/export?format=csv")->streamedContent();
        $lines = array_values(array_filter(explode("\n", trim(substr($csv, 3)))));
        $row = array_combine(str_getcsv($lines[0]), str_getcsv($lines[1]));

        $this->assertSame('hello@vd.pk', $row['Email']);
        $this->assertSame('likely_valid', $row['Email verdict']);
        $this->assertSame('info@vd.pk', $row['Guessed emails (unverified)']);
        $this->assertSame('verified', $row['Phone verdict']);
        $this->assertSame('promising', $row['Tier']);
        $this->assertStringNotContainsString('old@gone.pk', $csv);
    }
}
