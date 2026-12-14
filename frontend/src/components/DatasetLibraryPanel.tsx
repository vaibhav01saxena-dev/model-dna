import { useState } from 'react';
import {
  ApiClientError,
  importCustomDataset,
  type DatasetImportResponse,
  type DatasetSummary,
  type RequirementCategory,
} from '../services/apiClient';

interface DatasetLibraryPanelProps {
  datasets: DatasetSummary[];
  selectedDatasetIds: string[];
  isBusy: boolean;
  onToggleDataset: (datasetId: string) => void;
  onDatasetImported: (newDatasetId: string) => Promise<void>;
}

const IMPORT_CATEGORIES: RequirementCategory[] = [
  'correctness',
  'structured_output',
  'instruction_following',
  'multilingual',
  'privacy',
];

export function DatasetLibraryPanel({
  datasets,
  selectedDatasetIds,
  isBusy,
  onToggleDataset,
  onDatasetImported,
}: DatasetLibraryPanelProps) {
  const [showImport, setShowImport] = useState(false);
  const [name, setName] = useState('');
  const [category, setCategory] = useState<RequirementCategory>('correctness');
  const [format, setFormat] = useState<'json' | 'csv'>('csv');
  const [filename, setFilename] = useState('custom_dataset.csv');
  const [rawContent, setRawContent] = useState('');
  const [importing, setImporting] = useState(false);
  const [importError, setImportError] = useState<string | null>(null);
  const [importResult, setImportResult] = useState<DatasetImportResponse | null>(null);

  const handleFilePick = async (event: React.ChangeEvent<HTMLInputElement>) => {
    const file = event.target.files?.[0];
    if (!file) return;
    setFilename(file.name);
    if (file.name.toLowerCase().endsWith('.json')) {
      setFormat('json');
    } else if (file.name.toLowerCase().endsWith('.csv')) {
      setFormat('csv');
    }
    if (file.size > 1_048_576) {
      setImportError('Selected file exceeds the 1 MB maximum upload limit.');
      return;
    }
    const text = await file.text();
    setRawContent(text);
    setImportError(null);
  };

  const handleImportSubmit = async (event: React.FormEvent) => {
    event.preventDefault();
    setImportError(null);
    setImportResult(null);
    if (name.trim().length < 3 || rawContent.trim().length < 2) {
      setImportError('Provide a dataset name (3+ chars) and valid JSON or CSV content.');
      return;
    }

    setImporting(true);
    try {
      const result = await importCustomDataset({
        name: name.trim(),
        category,
        format,
        original_filename: filename.trim() || `custom.${format}`,
        raw_content: rawContent,
      });
      setImportResult(result);
      if (result.dataset) {
        await onDatasetImported(result.dataset.id);
        setName('');
        setRawContent('');
      }
    } catch (err) {
      if (err instanceof ApiClientError && err.details && typeof err.details === 'object') {
        const details = err.details as { rejected_rows?: Array<{ row_index: number; reason: string }> };
        if (details.rejected_rows?.length) {
          setImportError(
            `${err.message} First issue (row ${details.rejected_rows[0].row_index}): ${details.rejected_rows[0].reason}`,
          );
          return;
        }
      }
      setImportError(err instanceof Error ? err.message : 'Dataset import failed.');
    } finally {
      setImporting(false);
    }
  };

  return (
    <section className="panel" aria-labelledby="tl-datasets-heading">
      <div className="panel-header">
        <h2 id="tl-datasets-heading" className="panel-title">
          2. Benchmark Dataset Library ({datasets.length})
        </h2>
        <button
          type="button"
          className="btn btn-sm"
          onClick={() => setShowImport((prev) => !prev)}
          disabled={isBusy || importing}
        >
          {showImport ? 'Close Custom Import' : 'Import Custom Dataset'}
        </button>
      </div>

      {datasets.length === 0 ? (
        <p className="notice-banner-text">
          No benchmark datasets loaded. Connect to backend to inspect curated datasets.
        </p>
      ) : (
        <div className="data-table-wrap">
          <table className="data-table">
            <thead>
              <tr>
                <th>Use</th>
                <th>Dataset</th>
                <th>Category</th>
                <th>Provenance</th>
                <th>Records</th>
              </tr>
            </thead>
            <tbody>
              {datasets.map((ds) => {
                const checked = selectedDatasetIds.includes(ds.id);
                return (
                  <tr key={ds.id}>
                    <td>
                      <input
                        type="checkbox"
                        aria-label={`Select dataset ${ds.name}`}
                        checked={checked}
                        onChange={() => onToggleDataset(ds.id)}
                        disabled={isBusy}
                      />
                    </td>
                    <td>
                      <div>
                        <strong>{ds.name}</strong>{' '}
                        <span className="mono" style={{ fontSize: '11px', color: 'var(--color-text-muted)' }}>
                          v{ds.version}
                        </span>
                      </div>
                      <div style={{ fontSize: '12px', color: 'var(--color-text-secondary)' }}>
                        {ds.intended_scope}
                      </div>
                      <div className="mono" style={{ fontSize: '11px', color: 'var(--color-text-muted)' }}>
                        {ds.id} · {ds.source_kind}
                        {ds.supported_languages.length > 0
                          ? ` · languages: ${ds.supported_languages.join(', ')}`
                          : ''}
                      </div>
                    </td>
                    <td>
                      <span className="badge">{ds.category}</span>
                    </td>
                    <td>
                      <span className="badge">{ds.provenance_type}</span>
                    </td>
                    <td className="mono">{ds.record_count}</td>
                  </tr>
                );
              })}
            </tbody>
          </table>
        </div>
      )}

      {showImport && (
        <form
          onSubmit={(e) => void handleImportSubmit(e)}
          style={{
            marginTop: '14px',
            paddingTop: '14px',
            borderTop: '1px solid var(--color-border-default)',
          }}
        >
          <h3 style={{ margin: '0 0 8px', fontSize: '13px' }}>
            Import Custom JSON / CSV Dataset (max 1 MB, max 200 records)
          </h3>

          {importError && (
            <div className="error-box" role="alert">
              {importError}
            </div>
          )}

          {importResult && (
            <div className="ok-box" role="status">
              Imported {importResult.imported_count} valid record(s). Rejected:{' '}
              {importResult.rejected_count} (duplicates: {importResult.duplicate_count}).
              {importResult.rejected_rows.length > 0 && (
                <ul className="list-plain">
                  {importResult.rejected_rows.slice(0, 5).map((r) => (
                    <li key={`${r.row_index}-${r.reason}`}>
                      Row {r.row_index}: {r.reason}
                    </li>
                  ))}
                </ul>
              )}
            </div>
          )}

          <div className="form-row" style={{ marginBottom: '10px' }}>
            <label className="field-group">
              <span className="field-label">Dataset Name</span>
              <input
                className="input"
                value={name}
                onChange={(e) => setName(e.target.value)}
                placeholder="e.g. Custom Support Policy QA"
                minLength={3}
                required
              />
            </label>
            <label className="field-group">
              <span className="field-label">Category</span>
              <select
                className="select"
                value={category}
                onChange={(e) => setCategory(e.target.value as RequirementCategory)}
              >
                {IMPORT_CATEGORIES.map((cat) => (
                  <option key={cat} value={cat}>
                    {cat}
                  </option>
                ))}
              </select>
            </label>
            <label className="field-group" style={{ maxWidth: '130px' }}>
              <span className="field-label">Format</span>
              <select
                className="select"
                value={format}
                onChange={(e) => setFormat(e.target.value as 'json' | 'csv')}
              >
                <option value="csv">csv</option>
                <option value="json">json</option>
              </select>
            </label>
            <label className="field-group">
              <span className="field-label">Filename</span>
              <input
                className="input"
                value={filename}
                onChange={(e) => setFilename(e.target.value)}
              />
            </label>
          </div>

          <div style={{ marginBottom: '10px' }}>
            <label className="field-group">
              <span className="field-label">Upload File (optional) or Paste Content</span>
              <input
                type="file"
                accept=".json,.csv,application/json,text/csv"
                onChange={(e) => void handleFilePick(e)}
                style={{ fontSize: '12px', marginBottom: '6px' }}
              />
              <textarea
                aria-label="Custom dataset content"
                className="textarea"
                rows={4}
                value={rawContent}
                onChange={(e) => setRawContent(e.target.value)}
                placeholder='CSV headers: title,reference_context,prompt,expected_answer OR JSON array of {title, prompt, expected_outcome}'
              />
            </label>
          </div>

          <button
            type="submit"
            className="btn btn-primary btn-sm"
            disabled={importing || isBusy}
          >
            {importing ? 'Validating & Importing...' : 'Validate & Import Dataset'}
          </button>
        </form>
      )}
    </section>
  );
}
