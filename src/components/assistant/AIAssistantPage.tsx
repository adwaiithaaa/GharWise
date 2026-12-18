import React, { useState } from 'react';
import {
  BrainCircuit,
  Check,
  Mic,
  MicOff,
  Send,
  Sparkles,
  Volume2,
} from 'lucide-react';
import { useGharWise } from '../../context/GharWiseContext';
import { CoordinatorActionResponse } from '../../types';
import { StatusBadge } from '../common/StatusBadge';

interface ChatTurn {
  id: string;
  role: 'user' | 'assistant';
  text: string;
  response?: CoordinatorActionResponse;
  applied?: boolean;
}

const EXAMPLE_QUERIES = [
  'Mom has work until 8 PM. Aarav has swimming at 5:30 PM. Dad is free after 5.',
  'Who is free to pick up Aarav tomorrow?',
  'What does everyone have planned this weekend?',
  'When is our electricity bill due?',
  'Add swimming class every Tuesday at 5:30 PM.',
  'Plan a Diwali gathering for 15 guests.',
];

export const AIAssistantPage: React.FC = () => {
  const { askCoordinator, commitCoordinatorAction, can } = useGharWise();
  const [input, setInput] = useState('');
  const [listening, setListening] = useState(false);
  const [loading, setLoading] = useState(false);
  const [turns, setTurns] = useState<ChatTurn[]>([
    {
      id: 'intro-1',
      role: 'assistant',
      text: 'Hello! I am your GharWise AI Family Coordinator. Ask about household availability, schedule conflicts, recurring activities, utility bills, or festive event planning. I will always confirm before changing any household record.',
    },
  ]);

  const sendPrompt = async (promptText: string) => {
    const trimmed = promptText.trim();
    if (!trimmed) return;

    const userTurn: ChatTurn = {
      id: `u-${Date.now()}`,
      role: 'user',
      text: trimmed,
    };
    setTurns((prev) => [...prev, userTurn]);
    setInput('');
    setLoading(true);

    try {
      const res = await askCoordinator(trimmed);
      const aiTurn: ChatTurn = {
        id: `a-${Date.now()}`,
        role: 'assistant',
        text: res.reply,
        response: res,
        applied: false,
      };
      setTurns((prev) => [...prev, aiTurn]);
    } finally {
      setLoading(false);
    }
  };

  const handleVoiceToggle = () => {
    const SpeechRecognition =
      (window as unknown as { SpeechRecognition?: new () => unknown; webkitSpeechRecognition?: new () => unknown }).SpeechRecognition ||
      (window as unknown as { webkitSpeechRecognition?: new () => unknown }).webkitSpeechRecognition;

    if (!SpeechRecognition) {
      // Clean browser fallback when SpeechRecognition API is unavailable
      setInput('Who is free to pick up Aarav tomorrow?');
      return;
    }

    if (listening) {
      setListening(false);
      return;
    }

    try {
      // eslint-disable-next-line @typescript-eslint/no-explicit-any
      const recognition = new (SpeechRecognition as any)();
      recognition.lang = 'en-IN';
      recognition.interimResults = false;
      setListening(true);
      // eslint-disable-next-line @typescript-eslint/no-explicit-any
      recognition.onresult = (event: any) => {
        const transcript = event.results?.[0]?.[0]?.transcript || '';
        setInput(transcript);
        setListening(false);
      };
      recognition.onerror = () => setListening(false);
      recognition.onend = () => setListening(false);
      recognition.start();
    } catch {
      setListening(false);
    }
  };

  const handleConfirmAction = (turnId: string, res: CoordinatorActionResponse) => {
    if (!res.proposedAction) return;
    commitCoordinatorAction(res.proposedAction);
    setTurns((prev) =>
      prev.map((t) => (t.id === turnId ? { ...t, applied: true } : t))
    );
  };

  return (
    <div className="space-y-6 max-w-4xl mx-auto">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div>
          <h1 className="text-2xl font-extrabold text-[#1E2B24]">AI Family Coordinator</h1>
          <p className="text-xs sm:text-sm text-[#5E6E64]">
            Natural-language scheduling, conflict detection, and structured action proposals (Amazon Bedrock ready).
          </p>
        </div>
        <StatusBadge label="Confirmation-Gated Actions" tone="green" dot />
      </div>

      {/* Quick Prompt Chips */}
      <div className="flex flex-wrap gap-2">
        {EXAMPLE_QUERIES.map((q) => (
          <button
            key={q}
            onClick={() => sendPrompt(q)}
            className="px-3 py-1.5 rounded-full bg-white border border-[#E5DEC9] text-xs font-medium text-[#2F3E35] hover:border-[#236B45] hover:bg-[#E6F2EA]/50 transition-colors text-left"
          >
            {q}
          </button>
        ))}
      </div>

      {/* Conversation Container */}
      <div className="rounded-3xl bg-white border border-[#EAE3D2] shadow-card flex flex-col h-[540px]">
        <div className="flex-1 overflow-y-auto p-5 space-y-4">
          {turns.map((turn) => (
            <div
              key={turn.id}
              className={`flex ${turn.role === 'user' ? 'justify-end' : 'justify-start'}`}
            >
              <div
                className={`max-w-[85%] rounded-2xl p-4 ${
                  turn.role === 'user'
                    ? 'bg-[#236B45] text-white'
                    : 'bg-[#FAF7EF] border border-[#EAE3D2] text-[#1E2B24]'
                }`}
              >
                {turn.role === 'assistant' && (
                  <div className="flex items-center gap-1.5 mb-1.5 text-[11px] font-bold text-[#236B45]">
                    <Sparkles className="h-3.5 w-3.5" />
                    GharWise Coordinator
                  </div>
                )}
                <p className="text-sm leading-relaxed">{turn.text}</p>

                {turn.response && (
                  <div className="mt-3 pt-3 border-t border-[#E5DEC9] space-y-2.5">
                    <div className="flex items-center gap-1.5 text-[11px] font-bold text-[#415047]">
                      <BrainCircuit className="h-3.5 w-3.5 text-[#236B45]" />
                      Deterministic Schedule Reasoning
                    </div>
                    <ul className="space-y-1 text-xs text-[#54645B]">
                      {turn.response.reasoning.map((r, i) => (
                        <li key={i}>• {r}</li>
                      ))}
                    </ul>

                    {turn.response.proposedAction && (
                      <div className="pt-1 flex flex-wrap items-center gap-2">
                        {turn.applied ? (
                          <StatusBadge label="Confirmed & Applied to Household" tone="green" dot />
                        ) : (
                          can('confirm_ai_suggestion') && (
                            <button
                              onClick={() => handleConfirmAction(turn.id, turn.response!)}
                              className="inline-flex items-center gap-1.5 px-4 py-2 rounded-xl bg-[#236B45] text-white text-xs font-bold hover:bg-[#1C5537]"
                            >
                              <Check className="h-3.5 w-3.5" />
                              Confirm &amp; Execute
                            </button>
                          )
                        )}
                      </div>
                    )}
                  </div>
                )}
              </div>
            </div>
          ))}
          {loading && (
            <div className="text-xs font-semibold text-[#236B45] px-2">
              Checking household schedules and conflict buffers...
            </div>
          )}
        </div>

        {/* Input Bar */}
        <form
          onSubmit={(e) => {
            e.preventDefault();
            sendPrompt(input);
          }}
          className="p-4 border-t border-[#EFE9D8] bg-[#FDFCF9] rounded-b-3xl flex items-center gap-2.5"
        >
          <button
            type="button"
            onClick={handleVoiceToggle}
            className={`p-2.5 rounded-xl border transition-colors ${
              listening
                ? 'bg-[#FCEBE7] border-[#D97B48] text-[#B2432F]'
                : 'bg-white border-[#DDD5C2] text-[#4B5A51] hover:bg-[#FAF7EF]'
            }`}
            title="Voice input (Web Speech API / demo transcript fallback)"
            aria-label="Voice input"
          >
            {listening ? <MicOff className="h-4 w-4" /> : <Mic className="h-4 w-4" />}
          </button>

          <input
            type="text"
            value={input}
            onChange={(e) => setInput(e.target.value)}
            placeholder="Ask about availability, add recurring classes, check bills, or plan an event..."
            className="flex-1 px-4 py-2.5 rounded-xl border border-[#DDD5C2] bg-white text-sm focus:outline-none focus:ring-2 focus:ring-[#236B45]/25 focus:border-[#236B45]"
          />

          <button
            type="submit"
            disabled={!input.trim() || loading}
            className="inline-flex items-center gap-1.5 px-4 py-2.5 rounded-xl bg-[#236B45] text-white text-xs font-bold hover:bg-[#1C5537] disabled:opacity-50"
          >
            <Send className="h-4 w-4" />
            Send
          </button>
        </form>
      </div>

      <p className="text-[11px] text-[#78877D] flex items-center gap-1.5">
        <Volume2 className="h-3.5 w-3.5" />
        Voice-ready UI uses browser SpeechRecognition when supported, or inserts a sample voice query if unavailable.
      </p>
    </div>
  );
};
