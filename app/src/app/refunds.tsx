import { LegalPage } from '@/components/legal-page';
import { refunds } from '@/content/legal';

export default function RefundsPage() {
  return <LegalPage name="refunds" shipped={refunds} />;
}
