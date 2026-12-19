const BILL_CURRENCY_FORMATS: Record<string, { symbol: string; locale: string }> = {
  INR: { symbol: '₹', locale: 'en-IN' },
  USD: { symbol: '$', locale: 'en-US' },
  EUR: { symbol: '€', locale: 'de-DE' },
  GBP: { symbol: '£', locale: 'en-GB' },
  AED: { symbol: 'AED ', locale: 'en-AE' },
};

export function formatBillAmount(amount: number, currency?: string | null): string {
  const value = Number(amount || 0);
  if (currency) {
    const fmt = BILL_CURRENCY_FORMATS[currency];
    if (fmt) {
      const num = new Intl.NumberFormat(fmt.locale, {
        minimumFractionDigits: 2,
        maximumFractionDigits: 2,
      }).format(value);
      return `${fmt.symbol}${num}`;
    }
    return `${currency} ${value.toLocaleString('en-US')}`;
  }
  if (currency === '') {
    return new Intl.NumberFormat('en-US', {
      minimumFractionDigits: 2,
      maximumFractionDigits: 2,
    }).format(value);
  }
  return `₹${value.toLocaleString('en-IN')}`;
}
