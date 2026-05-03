// frontend/src/components/QueryResultsTable.tsx
import React from 'react';
import { Table, Columns } from 'lucide-react';

interface QueryResultsTableProps {
    data: any[];
    columns: string[];
}

const QueryResultsTable: React.FC<QueryResultsTableProps> = ({ data, columns }) => {
    if (!data || data.length === 0) {
        return (
            <div className="flex flex-col items-center justify-center p-12 text-[var(--text)]/20">
                <Table size={48} className="mb-4" />
                <p>No results to display</p>
            </div>
        );
    }

    return (
        <div className="w-full overflow-auto custom-scrollbar">
            <table className="w-full text-left border-collapse min-w-full">
                <thead className="sticky top-0 bg-[var(--card)] border-b border-[var(--border)] z-10">
                    <tr>
                        {columns.map((col) => (
                            <th
                                key={col}
                                className="px-4 py-3 text-[10px] font-bold uppercase tracking-widest text-accent"
                            >
                                {col}
                            </th>
                        ))}
                    </tr>
                </thead>
                <tbody className="divide-y divide-[var(--border)]">
                    {data.map((row, i) => (
                        <tr key={i} className="hover:bg-[var(--card)]/50 transition-colors">
                            {columns.map((col) => (
                                <td key={col} className="px-4 py-3 text-sm text-[var(--text)]/70 whitespace-nowrap">
                                    {row[col] === null ? (
                                        <span className="text-[var(--text)]/10 italic text-xs">null</span>
                                    ) : (
                                        String(row[col])
                                    )}
                                </td>
                            ))}
                        </tr>
                    ))}
                </tbody>
            </table>
        </div>
    );
};

export default QueryResultsTable;
