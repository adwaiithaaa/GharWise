import React, { useMemo, useState } from 'react';
import {
  CheckCircle2,
  CloudUpload,
  FileText,
  Info,
  Receipt,
  Repeat,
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

export const BillsDocumentsPage: React.FC = () => {
  const { bills, uploadBillDocument, markBillPaid, can } = useGharWise();
  const [title, setTitle] = useState('');
  const [filename, setFilename] = useState('electricity-bill-dec.pdf');
  const [rawText, setRawText] = useState('Tata Power Bill Amount ₹2890 Due 2026-12-28');
  const [recurring, setRecurring] = useState(true);

  const handleFilePick = (e: React.ChangeEvent<HTMLInputElement>) => {
    const file = e.target.files?.[0];
    if (!file) return;
    setFilename(file.name);
    if (!title) {
      setTitle(file.name.replace(/\.[^/.]+$/, '').replace(/[-_]/g, ' '));
    }
  };

  const handleUpload = (e: React.FormEvent) => {
    e.preventDefault();
    uploadBillDocument(title, filename, rawText, recurring);
    setTitle('');
  };

  const chartData = useMemo(() => {
    const grouped: Record<string, number> = {};
    bills.forEach((b) => {
      grouped[b.category] = (grouped[b.category] || 0) + b.amount;
    });
    return Object.entries(grouped).map(([category, amount]) => ({ category, amount }));
  }, [bills]);

  const upcomingTotal = bills
    .filter((b) => b.status !== 'Paid')
    .reduce((sum, b) => sum + b.amount, 0);

  return (
    <div className="space-y-6">
      <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-3">
        <div>
          <h1 className="text-2xl font-extrabold text-[#1E2B24]">Bills &amp; Documents</h1>
          <p className="text-xs sm:text-sm text-[#5E6E64]">
            Amazon S3 document vault with bill amount &amp; due-date extraction and EventBridge payment reminders.
          </p>
        </div>
        <StatusBadge label={`Upcoming Due: ₹${upcomingTotal.toLocaleString('en-IN')}`} tone="amber" />
      </div>

      {/* Clear Extraction Labeling */}
      <div className="rounded-2xl bg-[#F2F7FB] border border-[#C4DDF2] px-4 py-3 flex items-start gap-3 text-xs text-[#28557A]">
        <Info className="h-4 w-4 shrink-0 mt-0.5" />
        <p>
          <strong>AWS Integration Status:</strong> In AWS mode, uploaded PDFs/images are stored in{' '}
          <code className="font-mono">Amazon S3</code> and parsed via{' '}
          <code className="font-mono">Amazon Textract</code>. In local demo mode, files use our
          clearly labeled local pattern extractor fallback.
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
              <div>
                <label className="block text-xs font-semibold text-[#415047] mb-1">
                  Select Document (PDF / Image)
                </label>
                <input
                  type="file"
                  accept=".pdf,.png,.jpg,.jpeg,.txt"
                  onChange={handleFilePick}
                  className="w-full text-xs text-[#5E6E64] file:mr-3 file:py-2 file:px-3 file:rounded-xl file:border-0 file:bg-[#E6F2EA] file:text-[#236B45] file:font-bold"
                />
              </div>

              <div>
                <label className="block text-xs font-semibold text-[#415047] mb-1">
                  Document Title
                </label>
                <input
                  type="text"
                  placeholder="e.g. Adani Electricity December Bill"
                  value={title}
                  onChange={(e) => setTitle(e.target.value)}
                  className="w-full px-3.5 py-2 rounded-xl border border-[#DDD5C2] text-sm"
                />
              </div>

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

              <label className="flex items-center gap-2 text-xs font-medium text-[#415047]">
                <input
                  type="checkbox"
                  checked={recurring}
                  onChange={(e) => setRecurring(e.target.checked)}
                  className="rounded border-[#C6BEB0] text-[#236B45]"
                />
                Track as recurring monthly bill
              </label>

              <button
                type="submit"
                className="w-full py-2.5 rounded-xl bg-[#236B45] text-white text-xs font-bold hover:bg-[#1C5537]"
              >
                Extract &amp; Save to Vault
              </button>
            </>
          )}
        </form>

        {/* Spend Analytics Chart */}
        <div className="lg:col-span-7 rounded-3xl bg-white border border-[#EAE3D2] shadow-card p-5">
          <h3 className="text-base font-bold text-[#1E2B24] mb-1">Monthly Bills Breakdown</h3>
          <p className="text-xs text-[#6A7970] mb-4">Total household obligations by bill category (₹)</p>
          <div className="h-56 w-full">
            <ResponsiveContainer width="100%" height="100%">
              <BarChart data={chartData}>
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
        </div>
      </div>

      {/* Document & Bill History */}
      <div className="rounded-3xl bg-white border border-[#EAE3D2] shadow-card p-5 space-y-3">
        <h3 className="text-base font-bold text-[#1E2B24]">Upcoming Deadlines &amp; Document History</h3>
        <div className="space-y-2.5">
          {bills.map((bill) => (
            <div
              key={bill.id}
              className="p-4 rounded-2xl bg-[#FAF7EF] border border-[#E6DEC8] flex flex-col sm:flex-row sm:items-center justify-between gap-3"
            >
              <div className="flex items-start gap-3">
                <div className="p-2.5 rounded-xl bg-white border border-[#EAE3D2] text-[#236B45]">
                  <Receipt className="h-5 w-5" />
                </div>
                <div>
                  <div className="flex flex-wrap items-center gap-2">
                    <p className="text-sm font-bold text-[#1E2B24]">{bill.title}</p>
                    <StatusBadge label={bill.category} tone="blue" />
                    {bill.recurring && (
                      <span className="inline-flex items-center gap-1 text-[11px] font-semibold text-[#236B45]">
                        <Repeat className="h-3 w-3" /> Recurring
                      </span>
                    )}
                  </div>
                  <p className="text-xs text-[#5E6E64] mt-1">
                    Due: <strong>{bill.dueDate}</strong> • S3 Key:{' '}
                    <code className="font-mono text-[11px]">{bill.s3Key}</code>
                  </p>
                  <p className="text-[11px] text-[#78877D] mt-0.5 flex items-center gap-1">
                    <FileText className="h-3 w-3" />
                    {bill.extractionMethod}
                  </p>
                </div>
              </div>

              <div className="flex items-center gap-3 self-end sm:self-center">
                <span className="text-base font-extrabold text-[#1E2B24]">
                  ₹{bill.amount.toLocaleString('en-IN')}
                </span>
                {bill.status === 'Paid' ? (
                  <StatusBadge label="Paid" tone="green" dot />
                ) : (
                  can('manage_bills') && (
                    <button
                      onClick={() => markBillPaid(bill.id)}
                      className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-xl bg-[#236B45] text-white text-xs font-bold hover:bg-[#1C5537]"
                    >
                      <CheckCircle2 className="h-3.5 w-3.5" />
                      Mark Paid
                    </button>
                  )
                )}
              </div>
            </div>
          ))}
        </div>
      </div>
    </div>
  );
};
