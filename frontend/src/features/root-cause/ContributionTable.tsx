import type { ContributionRow } from '../../api/contracts';
import { formatValue } from './rootCauseModel';

export function ContributionTable({ rows }: { rows: ContributionRow[] }) {
  return (
    <div className="rc-table-scroll">
      <table className="rc-contribution-table">
        <thead>
          <tr>
            <th>Chiều phân tích / Danh mục</th>
            <th>Kỳ trước</th>
            <th>Kỳ này</th>
            <th>Biến động tuyệt đối</th>
            <th>Tăng trưởng</th>
            <th>Đóng góp vào biến động</th>
          </tr>
        </thead>
        <tbody>
          {rows.map((row, index) => {
            const negative = (row.change ?? 0) < 0;
            const share = row.share_percent;
            return (
              <tr key={`${row.label}-${index}`}>
                <td>
                  <span className={`rc-category-dot rc-color-${index % 4}`} />
                  <strong>{row.label}</strong>
                </td>
                <td>{formatValue(row.previous)}</td>
                <td>
                  <strong>{formatValue(row.current)}</strong>
                </td>
                <td className={negative ? 'rc-negative' : 'rc-positive'}>
                  {formatValue(row.change, true)}
                </td>
                <td className={(row.growth_percent ?? 0) < 0 ? 'rc-negative' : 'rc-positive'}>
                  {formatValue(row.growth_percent, true)}
                  {row.growth_percent == null ? '' : '%'}
                </td>
                <td>
                  <div className={`rc-share ${share != null && share < 0 ? 'rc-negative' : ''}`}>
                    <span className="rc-share-track" aria-hidden="true">
                      <span
                        className={
                          share != null && share < 0 ? 'rc-share-negative' : `rc-color-${index % 4}`
                        }
                        style={{
                          width: `${share == null || !Number.isFinite(share) ? 0 : Math.min(100, Math.abs(share))}%`,
                        }}
                      />
                    </span>
                    <strong>
                      {formatValue(share)}
                      {share == null ? '' : '%'}
                    </strong>
                  </div>
                </td>
              </tr>
            );
          })}
        </tbody>
      </table>
    </div>
  );
}
