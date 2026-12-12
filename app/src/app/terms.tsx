import { LegalPage } from '@/components/legal-page';
import { terms } from '@/content/legal';

export default function TermsPage() {
  return <LegalPage name="terms" shipped={terms} />;
}
