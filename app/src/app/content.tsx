import { Page } from '@/components/page';
import { content } from '@/content/legal';

export default function ContentPage() {
  return <Page markdown={content} />;
}
