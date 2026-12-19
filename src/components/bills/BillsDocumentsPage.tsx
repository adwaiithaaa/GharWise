import React, { useMemo, useRef, useState } from 'react';
import {
  AlertTriangle,
  CheckCircle2,
  CloudUpload,
  ExternalLink,
  FileText,
  Info,
  Loader2,
  Receipt,
  Repeat,
  Trash2,
} from 'lucide-react';
import {
  Bar,
  BarChart,
  CartesianGrid,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from 'recharts';
import { useGharWise } from '../../context/GharWiseContext';
import { StatusBadge } from '../common/StatusBadge';
import { formatBillAmount } from '../../utils/formatBillAmount';

export const BillsDocumentsPage: React.FC = () => {
  const {
    isApiMode,
    bills,
    workspaceLoading,
    uploadBillDocument,
    markBillPaid,
    deleteBillDocument,
    openBillDocument,
    can,
  } = useGharWise();

  const fileInputRef = useRef<HTMLInputElement | null>(null);
  const [selectedFile, setSelectedFile] = useState<File | null>(null);
  const [title, setTitle] = useState('');
  const [filename, setFilename] = useState('electricity-bill-dec.pdf');
  const [rawText, setRawText] = useState('Tata Power Bill Amount ₹2890 Due 2026-12-28');
  const [recurring, setRecurring] = useState(true);
  const [uploading, setUploading] = useState(false);
  const [progressStage, setProgressStage] = useState('');
  const [uploadError, setUploadError] = useState('');
  const [busyBillId, setBusyBillId] = useState<string | null>(null);

  const handleFilePick = (e: React.ChangeEvent<HTMLInputElement>) => {
    const file = e.target.files?.[0];
    setUploadError('');
    if (!file) {
      setSelectedFile(null);
      return;
    }
    setSelectedFile(file);
    setFilename(file.name);
    if (!title.trim()) {
      setTitle(file.name.replace(/\.[^/.]+$/, '').replace(/[-_]+/g, ' ').trim());
    }
  };

  const handleUpload = async (e: React.FormEvent) => {
    e.preventDefault();
    setUploadError('');

    if (isApiMode && !selectedFile) {
      setUploadError(
        'Please select a PDF or image bill document (.pdf, .png, .jpg, .jpeg, .tif) to upload to Amazon S3.'
      );
      return;
    }

    setUploading(true);
    setProgressStage(
      isApiMode ? 'Starting S3 upload & Document OCR pipeline...' : 'Running local demo extractor...'
    );
    try {
      const res = await uploadBillDocument(
        title,
        selectedFile?.name || filename,
        rawText,
        recurring,
        selectedFile,
        (stage) => setProgressStage(stage)
      );
      if (res.error || !res.bill) {
        setUploadError(res.error || 'Bill upload or document OCR extraction failed.');
        return;
      }
      setTitle('');
      setSelectedFile(null);
      if (fileInputRef.current) {
        fileInputRef.current.value = '';
      }
    } finally {
      setUploading(false);
      setProgressStage('');
    }
  };

  const categoryChartData = useMemo(() => {
    const grouped: Record<string, number> = {};
    bills.forEach((b) => {
      grouped[b.category] = Math.round(((grouped[b.category] || 0) + Number(b.amount || 0)) * 100) / 100;
    });
    return Object.entries(grouped).map(([category, amount]) => ({ category, amount }));
  }, [bills]);

  const monthlySummary = useMemo(() => {
    const byMonth: Record<string, { month: string; total: number; count: number; upcoming: number }> = {};
    bills.forEach((b) => {
      const refDate = b.billingDate || b.dueDate || b.uploadedAt || '';
      const month = refDate.length >= 7 ? refDate.slice(0, 7) : 'Unknown';
      if (!byMonth[month]) {
        byMonth[month] = { month, total: 0, count: 0, upcoming: 0 };
      }
      const amt = Number(b.amount || 0);
      byMonth[month].total += amt;
      byMonth[month].count += 1;
      if (b.status !== 'Paid') {
        byMonth[month].upcoming += amt;
      }
    });
    return Object.values(byMonth).sort((a, b) => b.month.localeCompare(a.month));
  }, [bills]);

  const upcomingTotal = bills
    .filter((b) => b.status !== 'Paid')
    .reduce((sum, b) => sum + Number(b.amount || 0), 0);

  return (
    <div className="space-y-6">
      <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-3">
        <div>
          <h1 className="text-2xl font-extrabold text-[#1E2B24]">Bills &amp; Documents</h1>
          <p className="text-xs sm:text-sm text-[#5E6E64]">
            Amazon S3 document vault with open-source PDF/Tesseract OCR extraction &amp; DynamoDB persistence.
          </p>
        </div>
        <div className="flex items-center gap-2">
          {workspaceLoading && (
            <span className="inline-flex items-center gap-1 text-xs font-semibold text-[#236B45]">
              <Loader2 className="h-3.5 w-3.5 animate-spin" />
              Syncing...
            </span>
          )}
          <StatusBadge label={`Upcoming Due: ₹${upcomingTotal.toLocaleString('en-IN')}`} tone="amber" />
        </div>
      </div>

      {/* Mode Banner */}
      <div className="rounded-2xl bg-[#F2F7FB] border border-[#C4DDF2] px-4 py-3 flex items-start gap-3 text-xs text-[#28557A]">
        <Info className="h-4 w-4 shrink-0 mt-0.5" />
        <p>
          {isApiMode ? (
            <>
              <strong>AWS S3 + Document OCR Active:</strong> Files upload directly to{' '}
              <code className="font-mono">Amazon S3</code> via presigned URLs, are verified and
              parsed via <code className="font-mono">pypdf / Tesseract OCR</code>, and persist in{' '}
              <code className="font-mono">DynamoDB</code>. Demo text fallback is disabled.
            </>
          ) : (
            <>
              <strong>Local Demo Mode:</strong> Documents use the local pattern extractor fallback
              below. Enable <code className="font-mono">VITE_USE_API=true</code> to upload real
              PDFs/images to Amazon S3 + Document OCR.
            </>
          )}
        </p>
      </div>

      <div className="grid grid-cols-1 lg:grid-cols-12 gap-6 items-start">
        {/* Upload & Extract Card */}
        <form
          onSubmit={handleUpload}
          className="lg:col-span-5 rounded-3xl bg-white border border-[#EAE3D2] shadow-card p-5 space-y-4"
        >
          <div className="flex items-center gap-2">
            <CloudUpload className="h-5 w-5 text-[#236B45]" />
            <h3 className="text-base font-bold text-[#1E2B24]">Upload Bill or Document</h3>
          </div>

          {!can('manage_bills') ? (
            <p className="text-xs text-[#6A7970] bg-[#FAF7EF] p-3 rounded-xl">
              Bill uploads are restricted to Admin and Parent household roles.
            </p>
          ) : (
            <>
              {uploadError && (
                <div className="p-3 rounded-xl bg-[#FCEBE7] border border-[#F4CBC3] flex items-start gap-2 text-xs font-semibold text-[#B2432F]">
                  <AlertTriangle className="h-4 w-4 shrink-0 mt-0.5" />
                  <span>{uploadError}</span>
                </div>
              )}

              <div>
                <label
                  htmlFor="bill-file-input"
                  className="block text-xs font-semibold text-[#415047] mb-1"
                >
                  Select Document (PDF / PNG / JPG / TIFF)
                </label>
                <input
                  id="bill-file-input"
                  ref={fileInputRef}
                  type="file"
                  accept=".pdf,.png,.jpg,.jpeg,.tif,.tiff"
                  onChange={handleFilePick}
                  className="w-full text-xs text-[#5E6E64] file:mr-3 file:py-2 file:px-3 file:rounded-xl file:border-0 file:bg-[#E6F2EA] file:text-[#236B45] file:font-bold"
                />
                {selectedFile && (
                  <p className="text-[11px] text-[#236B45] font-semibold mt-1">
                    Selected: {selectedFile.name} ({Math.max(1, Math.round(selectedFile.size / 1024))}{' '}
                    KB)
                  </p>
                )}
              </div>

              <div>
                <label
                  htmlFor="bill-title-input"
                  className="block text-xs font-semibold text-[#415047] mb-1"
                >
                  Document Title {isApiMode ? '(Optional — defaults from OCR provider)' : ''}
                </label>
                <input
                  id="bill-title-input"
                  type="text"
                  placeholder="e.g. Adani Electricity December Bill"
                  value={title}
                  onChange={(e) => setTitle(e.target.value)}
                  className="w-full px-3.5 py-2 rounded-xl border border-[#DDD5C2] text-sm"
                />
              </div>

              {!isApiMode && (
                <div>
                  <label className="block text-xs font-semibold text-[#415047] mb-1">
                    Bill Text / OCR Preview (for Demo Extractor)
                  </label>
                  <textarea
                    rows={2}
                    value={rawText}
                    onChange={(e) => setRawText(e.target.value)}
                    className="w-full px-3.5 py-2 rounded-xl border border-[#DDD5C2] text-xs font-mono"
                  />
                </div>
              )}

              <label className="flex items-center gap-2 text-xs font-medium text-[#415047]">
                <input
                  type="checkbox"
                  checked={recurring}
                  onChange={(e) => setRecurring(e.target.checked)}
                  className="rounded border-[#C6BEB0] text-[#236B45]"
                />
                Track as recurring monthly bill (prevents duplicate same-month records)
              </label>

              {progressStage && (
                <div className="flex items-center gap-2 text-xs font-semibold text-[#236B45] bg-[#E7F2EA] px-3 py-2 rounded-xl">
                  <Loader2 className="h-3.5 w-3.5 animate-spin shrink-0" />
                  <span>{progressStage}</span>
                </div>
              )}

              <button
                type="submit"
                disabled={uploading}
                className="w-full inline-flex items-center justify-center gap-2 py-2.5 rounded-xl bg-[#236B45] text-white text-xs font-bold hover:bg-[#1C5537] disabled:opacity-50"
              >
                {uploading ? (
                  <>
                    <Loader2 className="h-4 w-4 animate-spin" />
                    Processing Document...
                  </>
                ) : isApiMode ? (
                  'Upload to S3 & Extract Bill'
                ) : (
                  'Extract & Save to Vault'
                )}
              </button>
            </>
          )}
        </form>

        {/* Spend Analytics Chart & Monthly Breakdown */}
        <div className="lg:col-span-7 rounded-3xl bg-white border border-[#EAE3D2] shadow-card p-5 space-y-4">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <div>
              <h3 className="text-base font-bold text-[#1E2B24]">Monthly Bills Breakdown</h3>
              <p className="text-xs text-[#6A7970]">
                Total persisted household obligations by category &amp; billing month (₹)
              </p>
            </div>
            {monthlySummary.length > 0 && (
              <div className="flex flex-wrap gap-1.5">
                {monthlySummary.slice(0, 3).map((m) => (
                  <StatusBadge
                    key={m.month}
                    label={`${m.month}: ₹${m.total.toLocaleString('en-IN')} (${m.count})`}
                    tone="blue"
                  />
                ))}
              </div>
            )}
          </div>

          {categoryChartData.length === 0 ? (
            <div className="h-56 flex items-center justify-center text-xs text-[#6A7970]">
              Upload a bill document to view your persisted category breakdown.
            </div>
          ) : (
            <div className="h-56 w-full">
              <ResponsiveContainer width="100%" height="100%">
                <BarChart data={categoryChartData}>
                  <CartesianGrid strokeDasharray="3 3" stroke="#EFE9D8" />
                  <XAxis dataKey="category" tick={{ fontSize: 12, fill: '#5E6E64' }} />
                  <YAxis tick={{ fontSize: 12, fill: '#5E6E64' }} />
                  <Tooltip
                    contentStyle={{
                      borderRadius: '12px',
                      borderColor: '#E5DEC9',
                      fontSize: '12px',
                    }}
                  />
                  <Bar dataKey="amount" fill="#236B45" radius={[8, 8, 0, 0]} />
                </BarChart>
              </ResponsiveContainer>
            </div>
          )}
        </div>
      </div>

      {/* Document & Bill History */}
      <div className="rounded-3xl bg-white border border-[#EAE3D2] shadow-card p-5 space-y-3">
        <h3 className="text-base font-bold text-[#1E2B24]">
          Upcoming Deadlines &amp; Document History ({bills.length})
        </h3>
        {bills.length === 0 ? (
          <div className="text-center py-8 text-xs text-[#6A7970]">
            No bills uploaded for this household yet.
          </div>
        ) : (
          <div className="space-y-2.5">
            {bills.map((bill) => {
              const isBusy = busyBillId === bill.id;
              return (
                <div
                  key={bill.id}
                  className="p-4 rounded-2xl bg-[#FAF7EF] border border-[#E6DEC8] flex flex-col sm:flex-row sm:items-center justify-between gap-3"
                >
                  <div className="flex items-start gap-3 min-w-0">
                    <div className="p-2.5 rounded-xl bg-white border border-[#EAE3D2] text-[#236B45] shrink-0">
                      <Receipt className="h-5 w-5" />
                    </div>
                    <div className="min-w-0">
                      <div className="flex flex-wrap items-center gap-2">
                        <p className="text-sm font-bold text-[#1E2B24]">{bill.title}</p>
                        <StatusBadge label={bill.category} tone="blue" />
                        {bill.provider && (
                          <span className="text-[11px] font-semibold text-[#5E6E64]">
                            {bill.provider}
                          </span>
                        )}
                        {bill.recurring && (
                          <span className="inline-flex items-center gap-1 text-[11px] font-semibold text-[#236B45]">
                            <Repeat className="h-3 w-3" /> Recurring
                          </span>
                        )}
                      </div>
                      <p className="text-xs text-[#5E6E64] mt-1 break-all">
                        Due: <strong>{bill.dueDate}</strong>
                        {bill.billingDate ? ` • Billed: ${bill.billingDate}` : ''} • S3 Key:{' '}
                        <code className="font-mono text-[11px]">{bill.s3Key}</code>
                      </p>
                      <p className="text-[11px] text-[#78877D] mt-0.5 flex items-center gap-1">
                        <FileText className="h-3 w-3 shrink-0" />
                        {bill.extractionMethod}
                      </p>
                    </div>
                  </div>

                  <div className="flex flex-wrap items-center gap-2 self-end sm:self-center shrink-0">
                    <span className="text-base font-extrabold text-[#1E2B24] mr-1">
                      {formatBillAmount(bill.amount, bill.currency)}
                    </span>
                    {isApiMode && (
                      <button
                        type="button"
                        disabled={isBusy}
                        onClick={async () => {
                          setBusyBillId(bill.id);
                          try {
                            await openBillDocument(bill.id);
                          } finally {
                            setBusyBillId(null);
                          }
                        }}
                        className="inline-flex items-center gap-1 px-2.5 py-1.5 rounded-xl bg-white border border-[#DDD5C2] text-xs font-semibold text-[#28557A] hover:border-[#28557A]"
                        title="Open document from S3"
                      >
                        <ExternalLink className="h-3.5 w-3.5" />
                        View
                      </button>
                    )}
                    {bill.status === 'Paid' ? (
                      <StatusBadge label="Paid" tone="green" dot />
                    ) : (
                      can('manage_bills') && (
                        <button
                          type="button"
                          disabled={isBusy}
                          onClick={async () => {
                            setBusyBillId(bill.id);
                            try {
                              await markBillPaid(bill.id);
                            } finally {
                              setBusyBillId(null);
                            }
                          }}
                          className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-xl bg-[#236B45] text-white text-xs font-bold hover:bg-[#1C5537] disabled:opacity-50"
                        >
                          <CheckCircle2 className="h-3.5 w-3.5" />
                          Mark Paid
                        </button>
                      )
                    )}
                    {can('manage_bills') && (
                      <button
                        type="button"
                        disabled={isBusy}
                        onClick={async () => {
                          setBusyBillId(bill.id);
                          try {
                            await deleteBillDocument(bill.id);
                          } finally {
                            setBusyBillId(null);
                          }
                        }}
                        className="p-1.5 rounded-lg text-[#8D9991] hover:text-[#B2432F] hover:bg-[#FCEBE7]"
                        aria-label={`Delete ${bill.title}`}
                      >
                        <Trash2 className="h-4 w-4" />
                      </button>
                    )}
                  </div>
                </div>
              );
            })}
          </div>
        )}
      </div>
    </div>
  );
};
