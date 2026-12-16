import { LegalPage } from '@/components/legal-page';
import { privacy } from '@/content/legal';

export default function PrivacyPage() {
  return <LegalPage name="privacy" shipped={privacy} />;
}
