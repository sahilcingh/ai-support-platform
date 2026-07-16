import { useState } from 'react';
import { useNavigate } from 'react-router-dom';
import api from '../api/axios';

export default function Chat() {
  const navigate = useNavigate();
  const [messages, setMessages] = useState([]);
  const [question, setQuestion] = useState('');
  const [sessionId, setSessionId] = useState(null);
  const [loading, setLoading] = useState(false);
  const tenantId = localStorage.getItem('tenantId');

  const sendMessage = async () => {
    if (!question.trim()) return;
    const userMsg = { role: 'user', content: question };
    setMessages((prev) => [...prev, userMsg]);
    setQuestion('');
    setLoading(true);

    try {
      const res = await api.post('/api/chat', {
        question: userMsg.content,
        sessionId,
        tenantId,
        customerId: '00000000-0000-0000-0000-000000000001',
      });

      const data = res.data.data;
      // Save sessionId so follow-up questions are part of the same session
      setSessionId(data.sessionId);

      const aiMsg = {
        role: 'ai',
        content: data.answer,
        confidence: data.confidence,
        handoffRequired: data.handoffRequired,
      };
      setMessages((prev) => [...prev, aiMsg]);
    } catch (err) {
      setMessages((prev) => [...prev, { role: 'ai', content: 'Error: ' + (err.response?.data?.error || err.message) }]);
    } finally {
      setLoading(false);
    }
  };

  const handleKeyDown = (e) => {
    if (e.key === 'Enter' && !e.shiftKey) {
      e.preventDefault();
      sendMessage();
    }
  };

  return (
    <div style={styles.container}>
      <div style={styles.header}>
        <h1 style={styles.title}>AI Chat</h1>
        <button style={styles.navBtn} onClick={() => navigate('/documents')}>Documents</button>
      </div>

      <div style={styles.chatBox}>
        {messages.length === 0 && (
          <p style={styles.empty}>Ask a question about your uploaded documents.</p>
        )}
        {messages.map((msg, i) => (
          <div key={i} style={msg.role === 'user' ? styles.userBubble : styles.aiBubble}>
            <p style={styles.bubbleText}>{msg.content}</p>
            {msg.role === 'ai' && msg.confidence !== undefined && (
              <div style={styles.meta}>
                <span>Confidence: {(msg.confidence * 100).toFixed(0)}%</span>
                {msg.handoffRequired && <span style={styles.handoff}>⚠ Escalated to human agent</span>}
              </div>
            )}
          </div>
        ))}
        {loading && <div style={styles.aiBubble}><p style={styles.bubbleText}>Thinking...</p></div>}
      </div>

      <div style={styles.inputRow}>
        <textarea
          style={styles.textarea}
          value={question}
          onChange={(e) => setQuestion(e.target.value)}
          onKeyDown={handleKeyDown}
          placeholder="Ask a question... (Enter to send)"
          rows={2}
        />
        <button style={styles.sendBtn} onClick={sendMessage} disabled={loading}>Send</button>
      </div>
    </div>
  );
}

const styles = {
  container: { maxWidth: '800px', margin: '0 auto', padding: '32px 16px', display: 'flex', flexDirection: 'column', height: '100vh', boxSizing: 'border-box' },
  header: { display: 'flex', justifyContent: 'space-between', alignItems: 'center', marginBottom: '16px' },
  title: { margin: 0, fontSize: '24px', fontWeight: '700' },
  navBtn: { padding: '8px 16px', background: '#4f46e5', color: '#fff', border: 'none', borderRadius: '6px', cursor: 'pointer', fontWeight: '600' },
  chatBox: { flex: 1, overflowY: 'auto', display: 'flex', flexDirection: 'column', gap: '12px', paddingBottom: '16px' },
  userBubble: { alignSelf: 'flex-end', background: '#4f46e5', color: '#fff', padding: '10px 16px', borderRadius: '16px 16px 4px 16px', maxWidth: '70%' },
  aiBubble: { alignSelf: 'flex-start', background: '#fff', border: '1px solid #e2e8f0', padding: '10px 16px', borderRadius: '16px 16px 16px 4px', maxWidth: '70%' },
  bubbleText: { margin: 0, fontSize: '14px', lineHeight: '1.5' },
  meta: { display: 'flex', gap: '12px', marginTop: '6px', fontSize: '11px', color: '#718096' },
  handoff: { color: '#e53e3e', fontWeight: '600' },
  empty: { color: '#a0aec0', textAlign: 'center', marginTop: '80px' },
  inputRow: { display: 'flex', gap: '8px', marginTop: '12px' },
  textarea: { flex: 1, padding: '10px 14px', borderRadius: '8px', border: '1px solid #cbd5e0', fontSize: '14px', resize: 'none', outline: 'none' },
  sendBtn: { padding: '0 20px', background: '#4f46e5', color: '#fff', border: 'none', borderRadius: '8px', fontWeight: '600', cursor: 'pointer', fontSize: '14px' },
};
