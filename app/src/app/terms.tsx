import { Page } from '@/components/page';
import { terms } from '@/content/legal';

export default function TermsPage() {
  return <Page markdown={terms} />;
}
