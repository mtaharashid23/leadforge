<?php

namespace App\Http\Controllers\Api\V1;

use App\Http\Controllers\Controller;
use App\Models\Business;
use App\Models\Search;
use App\Queries\LeadQuery;
use App\Support\Suppression;
use Illuminate\Http\Request;
use OpenSpout\Common\Entity\Row;
use OpenSpout\Writer\XLSX\Writer as XlsxWriter;
use Symfony\Component\HttpFoundation\StreamedResponse;

/** CSV / XLSX export of a search's leads. Suppressed leads are always excluded. */
class ExportController extends Controller
{
    private const HEADER = ['Name', 'Category', 'Phone', 'Phone verdict', 'Email', 'Email verdict', 'Guessed emails (unverified)', 'WhatsApp', 'Website', 'Address', 'Rating', 'Reviews', 'Score', 'Tier', 'Facebook', 'Instagram', 'LinkedIn', 'Sources', 'Latitude', 'Longitude', 'Status'];

    public function __invoke(Request $request, int $search): StreamedResponse
    {
        $search = Search::inWorkspace($request->user()->currentWorkspaceId())->findOrFail($search);
        $filters = $request->validate(['format' => ['required', 'in:csv,xlsx']] + LeadQuery::rules());
        $filters['include_suppressed'] = false;
        $query = LeadQuery::for($search, $filters)->with(['contacts', 'sourceRecords:id,source']);
        $name = 'leadforge-search-'.$search->id.'-'.now()->format('Ymd-His');

        return $filters['format'] === 'csv'
            ? response()->streamDownload(fn () => $this->csv($query), "{$name}.csv", ['Content-Type' => 'text/csv; charset=UTF-8'])
            : response()->streamDownload(fn () => $this->xlsx($query), "{$name}.xlsx", ['Content-Type' => 'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet']);
    }

    private function csv($query): void
    {
        $out = fopen('php://output', 'w');
        fwrite($out, "\u{FEFF}"); // Excel-friendly UTF-8
        fputcsv($out, self::HEADER);
        $query->chunk(500, function ($leads) use ($out) {
            foreach ($leads as $lead) {
                fputcsv($out, array_map([$this, 'safeCell'], $this->row($lead)));
            }
        });
        fclose($out);
    }

    private function xlsx($query): void
    {
        $writer = new XlsxWriter;
        $writer->openToFile('php://output');
        $writer->addRow(Row::fromValues(self::HEADER));
        $query->chunk(500, function ($leads) use ($writer) {
            foreach ($leads as $lead) {
                $writer->addRow(Row::fromValues(array_map([$this, 'safeCell'], $this->row($lead))));
            }
        });
        $writer->close();
    }

    /** @return list<string|int|float|null> */
    private function row(Business $b): array
    {
        // A contact suppressed via another lead (or by hand) must never leave in an export.
        $blockedEmails = Suppression::suppressedValues($b->workspace_id, 'email', $b->contacts->where('kind', 'email')->pluck('value'));
        $blockedPhones = Suppression::suppressedValues($b->workspace_id, 'phone', $b->contacts->whereIn('kind', ['phone', 'whatsapp'])->pluck('value'));
        $contacts = $b->contacts->reject(fn ($c) => ($c->kind === 'email' && isset($blockedEmails[$c->value]))
            || (in_array($c->kind, ['phone', 'whatsapp'], true) && isset($blockedPhones[$c->value])));
        $first = fn (string $kind, ?string $label = null) => $contacts->first(fn ($c) => $c->kind === $kind && ($label === null || $c->label === $label))?->value;
        // Published emails that did not fail verification; guesses go in their own, clearly labelled column.
        $published = $contacts->where('kind', 'email')->where('origin', '!=', 'guessed')->where('verdict', '!=', 'invalid');
        $emails = $published->pluck('value')->implode('; ') ?: $b->email;
        $guessed = $contacts->where('kind', 'email')->where('origin', 'guessed')->where('verdict', '!=', 'invalid')->pluck('value')->implode('; ');

        return [
            $b->name, $b->primary_category, $b->phone_e164, $b->phone_verdict, $emails, $b->email_verdict, $guessed ?: null,
            $first('whatsapp'), $b->website, $b->address, $b->rating, $b->review_count, $b->score, $b->tier,
            $first('social', 'facebook'), $first('social', 'instagram'), $first('social', 'linkedin'),
            $b->sourceRecords->pluck('source')->unique()->implode(', '), $b->lat, $b->lng, $b->status,
        ];
    }

    /** Neutralise spreadsheet formula injection (cells starting with = + - @ tab CR). */
    private function safeCell(string|int|float|null $v): string|int|float|null
    {
        if (! is_string($v) || $v === '') {
            return $v;
        }
        // Phone numbers like +923001234567 stay untouched; other leading + / - is treated as a formula.
        $risky = str_contains("=@\t\r", $v[0]) || (($v[0] === '+' || $v[0] === '-') && ! preg_match('/^[+-][\d\s().-]+$/', $v));

        return $risky ? "'".$v : $v;
    }
}
