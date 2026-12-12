import { LegalPage } from '@/components/legal-page';
import { content } from '@/content/legal';

export default function ContentPage() {
  return <LegalPage name="content" shipped={content} />;
}
