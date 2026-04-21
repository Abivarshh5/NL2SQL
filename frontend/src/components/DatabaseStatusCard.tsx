// frontend/src/components/DatabaseStatusCard.tsx
import React, { useState, useEffect } from 'react';
import { motion, AnimatePresence } from 'framer-motion';
import { CheckCircle2, XCircle, Loader2, Database } from 'lucide-react';
import axios from 'axios';

const DatabaseStatusCard: React.FC = () => {
    const [status, setStatus] = useState<'loading' | 'connected' | 'error'>('loading');

    useEffect(() => {
        const checkConnection = async () => {
            try {
                const response = await axios.get('http://127.0.0.1:8001/db/status');
                if (response.data.connected) {
                    setStatus('connected');
                } else {
                    setStatus('error');
                }
            } catch (err) {
                setStatus('error');
            }
        };

        checkConnection();
        const interval = setInterval(checkConnection, 5000); // Re-check every 5s
        return () => clearInterval(interval);
    }, []);

    return (
        <motion.div
            initial={{ opacity: 0, y: 20 }}
            animate={{ opacity: 1, y: 0 }}
            className="glass-card neon-border p-6 w-full max-w-sm glow-hover"
        >
            <div className="flex items-center space-x-4">
                <div className={`p-3 rounded-xl bg-[var(--card)]`}>
                    <Database className="w-6 h-6 text-accent" />
                </div>
                <div className="flex-1">
                    <h3 className="text-sm font-medium text-[var(--text)]/60">Database Status</h3>
                    <div className="mt-1 flex items-center">
                        <AnimatePresence mode="wait">
                            {status === 'loading' && (
                                <motion.div
                                    key="loading"
                                    initial={{ opacity: 0 }}
                                    animate={{ opacity: 1 }}
                                    exit={{ opacity: 0 }}
                                    className="flex items-center space-x-2 text-[var(--text)]/80"
                                >
                                    <Loader2 className="w-4 h-4 animate-spin text-accent-cyan" />
                                    <span className="text-sm font-semibold tracking-wide">Checking...</span>
                                </motion.div>
                            )}
                            {status === 'connected' && (
                                <motion.div
                                    key="connected"
                                    initial={{ opacity: 0, scale: 0.9 }}
                                    animate={{ opacity: 1, scale: 1 }}
                                    className="flex items-center space-x-2 text-success"
                                >
                                    <CheckCircle2 className="w-4 h-4" />
                                    <span className="text-sm font-bold tracking-tight">Connected Successfully</span>
                                </motion.div>
                            )}
                            {status === 'error' && (
                                <motion.div
                                    key="error"
                                    initial={{ opacity: 0, scale: 0.9 }}
                                    animate={{ opacity: 1, scale: 1 }}
                                    className="flex items-center space-x-2 text-error"
                                >
                                    <XCircle className="w-4 h-4" />
                                    <span className="text-sm font-bold tracking-tight">Not Connected</span>
                                </motion.div>
                            )}
                        </AnimatePresence>
                    </div>
                </div>
            </div>

            <div className="mt-4 h-1 w-full bg-[var(--card)] rounded-full overflow-hidden">
                <motion.div
                    initial={{ width: "0%" }}
                    animate={{ width: status === 'connected' ? "100%" : "30%" }}
                    className={`h-full ${status === 'connected' ? 'bg-green-500 shadow-[0_0_10px_#22c55e]' : 'bg-red-500 shadow-[0_0_10px_#ef4444]'}`}
                />
            </div>
        </motion.div>
    );
};

export default DatabaseStatusCard;
