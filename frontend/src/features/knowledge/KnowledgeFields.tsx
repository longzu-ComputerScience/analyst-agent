import type { SelectHTMLAttributes } from 'react';
import { ChevronDown } from 'lucide-react';
import type { KnowledgeDocument } from '../../api/contracts';

export const sourceStatusLabels: Record<KnowledgeDocument['status'], string> = {
  active: 'Đang hiệu lực',
  superseded: 'Đã được thay thế',
  deprecated: 'Ngừng khuyến nghị',
  wontfix: 'Không áp dụng',
};

export function KnowledgeSelect(props: SelectHTMLAttributes<HTMLSelectElement>) {
  return (
    <span className="relative block">
      <select {...props} className="block w-full appearance-none pr-10" />
      <ChevronDown
        aria-hidden="true"
        size={16}
        className="pointer-events-none absolute top-1/2 right-4 -translate-y-1/2 text-secondary"
      />
    </span>
  );
}
