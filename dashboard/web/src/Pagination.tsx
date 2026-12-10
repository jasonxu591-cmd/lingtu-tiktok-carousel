import { ChevronLeft, ChevronRight } from "lucide-react"
import { Select } from "./Select"
import "./pagination.css"

interface PaginationProps {
  label: string
  page: number
  pageCount: number
  total: number
  pageSize: number
  pageSizes: readonly number[]
  onPageChange: (page: number) => void
  onPageSizeChange: (pageSize: number) => void
}

export function Pagination({ label, page, pageCount, total, pageSize, pageSizes, onPageChange, onPageSizeChange }: PaginationProps) {
  const firstItem = (page - 1) * pageSize + 1
  const lastItem = Math.min(page * pageSize, total)
  const pages = pageCount <= 7
    ? Array.from({ length: pageCount }, (_, index) => index + 1)
    : [...new Set([1, page - 1, page, page + 1, pageCount])].filter(number => number >= 1 && number <= pageCount)

  return <nav className="pagination" aria-label={label}>
    <p className="pagination-summary" role="status">
      {total > 0 && <>显示 <strong>{firstItem}–{lastItem}</strong> 条，</>}共 {total} 条
    </p>
    <div className="pagination-actions">
      <Select label="每页条数" value={String(pageSize)} selectedLabel={`每页 ${pageSize} 条`}
        options={pageSizes.map(size => ({ value: String(size), label: String(size) }))}
        onChange={value => onPageSizeChange(Number(value))} />
      {pageCount > 1 && <div className="pagination-pages">
        <button className="pagination-step" type="button" aria-label="上一页" disabled={page === 1}
          onClick={() => onPageChange(page - 1)}>
          <ChevronLeft size={15} aria-hidden="true" /><span>上一页</span>
        </button>
        {pages.flatMap((number, index) => {
          const button = <button type="button" key={number} aria-label={`第 ${number} 页`}
            aria-current={number === page ? "page" : undefined}
            onClick={() => { if (number !== page) onPageChange(number) }}>{number}</button>
          return index > 0 && number - pages[index - 1] > 1
            ? [<span className="pagination-gap" key={`gap-${number}`} aria-hidden="true">…</span>, button] : [button]
        })}
        <button className="pagination-step" type="button" aria-label="下一页" disabled={page === pageCount}
          onClick={() => onPageChange(page + 1)}>
          <span>下一页</span><ChevronRight size={15} aria-hidden="true" />
        </button>
      </div>}
    </div>
  </nav>
}
