/**
 * One of the terms and notices. The game's own copy is asked for, because it carries
 * the seller's details and says whether the text is in force; until it arrives, and if
 * it cannot be reached, the copy that shipped with the app is shown.
 */

import { useEffect, useState } from 'react';

import { Page } from '@/components/page';
import { fillLegal } from '@/content/fill';
import { useSession } from '@/lib/session';

export function LegalPage({ name, shipped }: { name: string; shipped: string }) {
  const { api } = useSession();
  const [markdown, setMarkdown] = useState(() => fillLegal(shipped));

  useEffect(() => {
    let live = true;
    api
      .legal(name)
      .then((found) => live && setMarkdown(found.markdown))
      .catch(() => undefined); // the shipped copy stays
    return () => {
      live = false;
    };
  }, [api, name]);

  return <Page markdown={markdown} />;
}
