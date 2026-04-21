import React, { useState } from 'react';
import { motion, AnimatePresence } from 'framer-motion';
import {
    Settings,
    Database,
    X,
    Server,
    Database as DbIcon,
    Lock,
    User,
    Globe,
    Hash,
    AlertCircle,
    CheckCircle2,
    Loader2
} from 'lucide-react';
import axios from 'axios';

interface DatabaseConfigPanelProps {
    onClose: () => void;
    onSuccess: () => void;
}

type DBType = 'sqlite' | 'postgresql' | 'mysql';

const DatabaseConfigPanel: React.FC<DatabaseConfigPanelProps> = ({ onClose, onSuccess }) => {
    const [dbType, setDbType] = useState<DBType>('sqlite');
    const [isSubmitting, setIsSubmitting] = useState(false);
    const [error, setError] = useState<string | null>(null);
    const [success, setSuccess] = useState(false);
    const [autoLimit, setAutoLimit] = useState(true);

    const [config, setConfig] = useState({
        database: '',
        host: 'localhost',
        port: '',
        username: '',
        password: ''
    });

    const handleInputChange = (e: React.ChangeEvent<HTMLInputElement>) => {
        setConfig({ ...config, [e.target.name]: e.target.value });
    };

    const handleSubmit = async (e: React.FormEvent) => {
        e.preventDefault();
        setIsSubmitting(true);
        setError(null);
        setSuccess(false);

        try {
            const payload = {
                db_type: dbType,
                ...config,
                port: config.port ? parseInt(config.port) : undefined,
                auto_limit: autoLimit
            };

            const response = await axios.post('http://127.0.0.1:8001/db/connect', payload);

            if (response.data.success) {
                setSuccess(true);
                setTimeout(() => {
                    onSuccess();
                    onClose();
                }, 1500);
            } else {
                setError(response.data.error || 'Failed to connect');
            }
        } catch (err: any) {
            setError(err.response?.data?.error || 'Connection failed. Please check your credentials and ensure the backend is running.');
        } finally {
            setIsSubmitting(false);
        }
    };

    return (
        <div className="fixed inset-0 z-50 flex items-center justify-center p-4 bg-slate-950/60 backdrop-blur-sm">
            <motion.div
                initial={{ opacity: 0, scale: 0.95 }}
                animate={{ opacity: 1, scale: 1 }}
                exit={{ opacity: 0, scale: 0.95 }}
                className="w-full max-w-2xl max-h-[90vh] overflow-y-auto custom-scrollbar shadow-2xl border border-[var(--border)] bg-[var(--dialog-bg)]"
            >
                <div className="flex items-center justify-between p-6 border-b border-[var(--border)] bg-[var(--card)]">
                    <div className="flex items-center space-x-3">
                        <div className="p-2 rounded-lg bg-accent/20">
                            <Settings size={20} className="text-accent" />
                        </div>
                        <h2 className="text-xl font-bold tracking-tight text-[var(--text)]">Database Configuration</h2>
                    </div>
                    <button
                        onClick={onClose}
                        className="p-2 hover:bg-[var(--card)] rounded-full transition-colors text-[var(--text)]/60 hover:text-[var(--text)]"
                    >
                        <X size={20} />
                    </button>
                </div>

                <form onSubmit={handleSubmit} className="p-8 space-y-8">
                    {/* DB Type Selection */}
                    <div className="grid grid-cols-3 gap-4">
                        {(['sqlite', 'postgresql', 'mysql'] as DBType[]).map((type) => (
                            <button
                                key={type}
                                type="button"
                                onClick={() => setDbType(type)}
                                className={`flex flex-col items-center justify-center p-4 rounded-xl border-2 transition-all duration-300 ${dbType === type
                                    ? 'bg-accent/10 border-accent text-accent shadow-[0_0_15px_rgba(34,211,238,0.2)]'
                                    : 'bg-[var(--card)] border-[var(--border)] text-[var(--text)]/40 hover:border-[var(--border)] hover:text-[var(--text)]/60'
                                    }`}
                            >
                                <div className={`p-2 rounded-lg mb-2 ${dbType === type ? 'bg-accent/20' : 'bg-[var(--card)]'}`}>
                                    <Database size={24} />
                                </div>
                                <span className="text-xs font-bold uppercase tracking-widest">{type}</span>
                            </button>
                        ))}
                    </div>

                    <div className="grid grid-cols-2 gap-6">
                        {/* Database Name/Path */}
                        <div className="space-y-2 col-span-2">
                            <label className="text-xs font-bold uppercase tracking-widest text-[var(--text)]/40 flex items-center mb-1">
                                <DbIcon size={14} className="mr-2" />
                                {dbType === 'sqlite' ? 'File Path' : 'Database Name'}
                            </label>
                            <input
                                type="text"
                                name="database"
                                required
                                value={config.database}
                                onChange={handleInputChange}
                                placeholder={dbType === 'sqlite' ? 'Path to .sqlite file' : 'Default Database'}
                                className="w-full bg-[var(--dialog-input-bg)] border border-[var(--border)] rounded-xl p-3 text-sm text-[var(--text)] focus:outline-none focus:ring-1 focus:ring-accent/30 transition-all placeholder:text-[var(--text)]/20"
                            />
                        </div>

                        {dbType !== 'sqlite' && (
                            <>
                                {/* Host */}
                                <div className="space-y-2">
                                    <label className="text-xs font-bold uppercase tracking-widest text-[var(--text)]/40 flex items-center mb-1">
                                        <Globe size={14} className="mr-2" />
                                        Host
                                    </label>
                                    <input
                                        type="text"
                                        name="host"
                                        required
                                        value={config.host}
                                        onChange={handleInputChange}
                                        placeholder="localhost"
                                        className="w-full bg-[var(--dialog-input-bg)] border border-[var(--border)] rounded-xl p-3 text-sm text-[var(--text)] focus:outline-none focus:ring-1 focus:ring-accent/30 transition-all placeholder:text-[var(--text)]/20"
                                    />
                                </div>

                                {/* Port */}
                                <div className="space-y-2">
                                    <label className="text-xs font-bold uppercase tracking-widest text-[var(--text)]/40 flex items-center mb-1">
                                        <Hash size={14} className="mr-2" />
                                        Port
                                    </label>
                                    <input
                                        type="number"
                                        name="port"
                                        value={config.port}
                                        onChange={handleInputChange}
                                        placeholder={dbType === 'postgresql' ? '5432' : '3306'}
                                        className="w-full bg-[var(--dialog-input-bg)] border border-[var(--border)] rounded-xl p-3 text-sm text-[var(--text)] focus:outline-none focus:ring-1 focus:ring-accent/30 transition-all placeholder:text-[var(--text)]/20"
                                    />
                                </div>

                                {/* Username */}
                                <div className="space-y-2">
                                    <label className="text-xs font-bold uppercase tracking-widest text-[var(--text)]/40 flex items-center mb-1">
                                        <User size={14} className="mr-2" />
                                        Username
                                    </label>
                                    <input
                                        type="text"
                                        name="username"
                                        required
                                        value={config.username}
                                        onChange={handleInputChange}
                                        placeholder="admin"
                                        className="w-full bg-[var(--dialog-input-bg)] border border-[var(--border)] rounded-xl p-3 text-sm text-[var(--text)] focus:outline-none focus:ring-1 focus:ring-accent/30 transition-all placeholder:text-[var(--text)]/20"
                                    />
                                </div>

                                {/* Password */}
                                <div className="space-y-2">
                                    <label className="text-xs font-bold uppercase tracking-widest text-[var(--text)]/40 flex items-center mb-1">
                                        <Lock size={14} className="mr-2" />
                                        Password
                                    </label>
                                    <input
                                        type="password"
                                        name="password"
                                        value={config.password}
                                        onChange={handleInputChange}
                                        placeholder="••••••••"
                                        className="w-full bg-[var(--dialog-input-bg)] border border-[var(--border)] rounded-xl p-3 text-sm text-[var(--text)] focus:outline-none focus:ring-1 focus:ring-accent/30 transition-all placeholder:text-[var(--text)]/20"
                                    />
                                </div>
                            </>
                        )}
                    </div>

                    <div className="flex items-center justify-between p-4 rounded-xl border border-[var(--border)] bg-[var(--card)]">
                        <div className="space-y-1">
                            <div className="text-xs font-bold uppercase tracking-widest text-[var(--text)]/60">Auto LIMIT Results</div>
                            <div className="text-[11px] text-[var(--text)]/40">Adds LIMIT 100 to non-COUNT queries</div>
                        </div>
                        <button
                            type="button"
                            onClick={() => setAutoLimit(!autoLimit)}
                            className={`px-4 py-2 rounded-lg text-xs font-bold uppercase tracking-widest transition-all ${
                                autoLimit
                                    ? 'bg-[var(--button-normal)] text-[var(--button-text)] border border-[var(--border)]'
                                    : 'bg-[var(--card)] text-[var(--text)]/50 border border-[var(--border)]'
                            }`}
                        >
                            {autoLimit ? 'On' : 'Off'}
                        </button>
                    </div>

                    <AnimatePresence>
                        {error && (
                            <motion.div
                                initial={{ opacity: 0, height: 0 }}
                                animate={{ opacity: 1, height: 'auto' }}
                                exit={{ opacity: 0, height: 0 }}
                                className="p-4 rounded-xl bg-red-500/10 border border-red-500/20 flex items-start space-x-3 text-red-400 text-sm"
                            >
                                <AlertCircle className="shrink-0 mt-0.5" size={16} />
                                <span>{error}</span>
                            </motion.div>
                        )}

                        {success && (
                            <motion.div
                                initial={{ opacity: 0, height: 0 }}
                                animate={{ opacity: 1, height: 'auto' }}
                                className="p-4 rounded-xl bg-green-500/10 border-2 border-green-500/20 flex items-center space-x-3 text-green-400 text-sm font-semibold"
                            >
                                <CheckCircle2 className="shrink-0" size={16} />
                                <span>Connection established successfully! Redirecting...</span>
                            </motion.div>
                        )}
                    </AnimatePresence>

                    <div className="flex justify-end pt-4">
                        <button
                            type="submit"
                            disabled={isSubmitting || success}
                            className="btn-premium flex items-center space-x-2 px-8 py-3 text-sm"
                        >
                            {isSubmitting ? (
                                <>
                                    <Loader2 className="w-5 h-5 animate-spin" />
                                    <span>Connecting...</span>
                                </>
                            ) : (
                                <>
                                    <Server className="w-5 h-5" />
                                    <span>Test & Connect</span>
                                </>
                            )}
                        </button>
                    </div>
                </form>
            </motion.div>
        </div>
    );
};

export default DatabaseConfigPanel;
