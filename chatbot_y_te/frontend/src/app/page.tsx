"use client";

import { ChatMessageList } from "@/components/ui/chat-message-list";
import ClaudeChatInput from "@/components/ui/claude-style-chat-input";
import { MessageLoading } from "@/components/ui/message-loading";
import { ResponseStream } from "@/components/ui/response-stream";
import { Typewriter } from "@/components/ui/typewriter";
import { AnimatePresence, motion } from "framer-motion";
import { Activity, AlertTriangle, Brain, ShieldCheck, Stethoscope } from "lucide-react";
import { useState } from "react";

interface Message {
  id: string;
  role: "user" | "assistant";
  content: string;
  isRedFlag?: boolean;
  isEmptyContext?: boolean;
  isNew?: boolean;
  timestamp: Date;
}

const API_URL = "http://localhost:8000";

const messageVariants = {
  hidden: (isUser: boolean) => ({
    opacity: 0,
    x: isUser ? 16 : -16,
    y: 6,
    scale: 0.97,
    filter: "blur(3px)",
  }),
  visible: {
    opacity: 1,
    x: 0,
    y: 0,
    scale: 1,
    filter: "blur(0px)",
    transition: {
      type: "spring" as const,
      stiffness: 260,
      damping: 28,
      mass: 0.7,
    },
  },
  exit: {
    opacity: 0,
    scale: 0.95,
    filter: "blur(2px)",
    transition: { duration: 0.2, ease: "easeOut" as const },
  },
};

const pulseRing = {
  initial: { scale: 1, opacity: 0.5 },
  animate: {
    scale: [1, 1.5, 1],
    opacity: [0.5, 0, 0.5],
    transition: {
      duration: 2,
      repeat: Infinity,
      ease: "easeInOut" as const,
    },
  },
};

function MessageBubble({ message, onStreamComplete }: { message: Message; onStreamComplete?: (id: string) => void }) {
  if (message.role === "user") {
    return (
      <motion.div
        className="flex justify-end mb-6"
        custom={true}
        variants={messageVariants}
        initial="hidden"
        animate="visible"
        exit="exit"
        layout
      >
        <motion.div
          className="max-w-[80%] px-4 py-3 rounded-2xl rounded-br-md bg-accent text-bg-0 text-[15px] leading-relaxed shadow-md"
          whileHover={{ scale: 1.01 }}
          transition={{ type: "spring", stiffness: 400, damping: 25 }}
        >
          {message.content}
        </motion.div>
      </motion.div>
    );
  }

  return (
    <motion.div
      className="flex justify-start mb-6 gap-3"
      custom={false}
      variants={messageVariants}
      initial="hidden"
      animate="visible"
      exit="exit"
      layout
    >
      <div className="flex-shrink-0 mt-1 relative">
        <motion.div
          className={`size-8 rounded-full flex items-center justify-center relative z-10 ${
            message.isRedFlag
              ? "bg-red-500/20 text-red-400"
              : "bg-accent/20 text-accent"
          }`}
          whileHover={{ scale: 1.1 }}
          transition={{ type: "spring", stiffness: 400 }}
        >
          {message.isRedFlag ? (
            <AlertTriangle className="size-4" />
          ) : (
            <Stethoscope className="size-4" />
          )}
        </motion.div>
        {message.isRedFlag && (
          <motion.div
            className="absolute inset-0 rounded-full bg-red-500/30"
            variants={pulseRing}
            initial="initial"
            animate="animate"
          />
        )}
      </div>
      <div
        className={`max-w-[85%] px-4 py-3 rounded-2xl rounded-bl-md text-[15px] leading-relaxed whitespace-pre-wrap ${
          message.isRedFlag
            ? "bg-red-500/10 border border-red-500/20 text-red-700 dark:text-red-200 shadow-red-500/5 shadow-lg"
            : "bg-bg-200 text-text-100 shadow-sm"
        }`}
      >
        {message.role === "assistant" && message.isNew ? (
          <ResponseStream
            textStream={message.content}
            mode="fade"
            speed={60}
            fadeDuration={600}
            segmentDelay={18}
            className="whitespace-pre-wrap"
            onComplete={() => onStreamComplete?.(message.id)}
          />
        ) : (
          message.content
        )}
      </div>
    </motion.div>
  );
}

function LoadingIndicator() {
  return (
    <motion.div
      className="flex justify-start mb-6 gap-3"
      initial={{ opacity: 0, y: 8, scale: 0.97 }}
      animate={{ opacity: 1, y: 0, scale: 1 }}
      exit={{ opacity: 0, y: -8, scale: 0.97, filter: "blur(2px)" }}
      transition={{ type: "spring", stiffness: 260, damping: 24 }}
    >
      <div className="flex-shrink-0 mt-1">
        <motion.div
          className="size-8 rounded-full bg-accent/20 flex items-center justify-center"
          animate={{
            scale: [1, 1.08, 1],
            rotate: [0, 3, -3, 0],
          }}
          transition={{ duration: 2.5, repeat: Infinity, ease: "easeInOut" }}
        >
          <Stethoscope className="size-4 text-accent" />
        </motion.div>
      </div>
      <div className="px-4 py-3 rounded-2xl rounded-bl-md bg-bg-200 shadow-sm">
        <div className="flex items-center gap-3 text-text-400 text-sm">
          <MessageLoading />
          <motion.span
            initial={{ opacity: 0, x: -4 }}
            animate={{ opacity: 1, x: 0 }}
            transition={{ delay: 0.3, duration: 0.3 }}
          >
            Đang phân tích và truy xuất dữ liệu...
          </motion.span>
        </div>
      </div>
    </motion.div>
  );
}

const featureItems = [
  { icon: Brain, label: "PhoBERT", desc: "Mã hóa ngữ nghĩa tiếng Việt" },
  { icon: Activity, label: "FAISS", desc: "Tìm kiếm vector tốc độ cao" },
  { icon: ShieldCheck, label: "Neo4j", desc: "Đồ thị tri thức y khoa" },
];

const containerVariants = {
  hidden: { opacity: 0 },
  visible: {
    opacity: 1,
    transition: {
      staggerChildren: 0.1,
      delayChildren: 0.2,
    },
  },
};

const itemVariants = {
  hidden: { opacity: 0, y: 20, filter: "blur(4px)" },
  visible: {
    opacity: 1,
    y: 0,
    filter: "blur(0px)",
    transition: { type: "spring" as const, stiffness: 300, damping: 25 },
  },
};

const suggestionVariants = {
  hidden: { opacity: 0, scale: 0.9 },
  visible: (i: number) => ({
    opacity: 1,
    scale: 1,
    transition: {
      delay: 0.5 + i * 0.08,
      type: "spring" as const,
      stiffness: 300,
      damping: 20,
    },
  }),
};

export default function Home() {
  const [messages, setMessages] = useState<Message[]>([]);
  const [isLoading, setIsLoading] = useState(false);

  const handleSend = async (data: {
    message: string;
    files: { id: string; file: File; type: string; preview: string | null; uploadStatus: string }[];
    pastedContent: { id: string; content: string; timestamp: Date }[];
    model: string;
    isThinkingEnabled: boolean;
  }) => {
    const content = data.message.trim();
    if (!content) return;

    const userMessage: Message = {
      id: Date.now().toString(),
      role: "user",
      content,
      timestamp: new Date(),
    };
    setMessages((prev) => [...prev, userMessage]);
    setIsLoading(true);

    try {
      const res = await fetch(`${API_URL}/chat`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ question: content }),
      });

      if (!res.ok) throw new Error(`API error: ${res.status}`);

      const responseData = await res.json();
      const assistantMessage: Message = {
        id: (Date.now() + 1).toString(),
        role: "assistant",
        content: responseData.answer,
        isRedFlag: responseData.is_red_flag,
        isEmptyContext: responseData.is_empty_context,
        isNew: true,
        timestamp: new Date(),
      };
      setMessages((prev) => [...prev, assistantMessage]);
    } catch {
      const errorMessage: Message = {
        id: (Date.now() + 1).toString(),
        role: "assistant",
        content:
          "Không thể kết nối đến hệ thống. Vui lòng đảm bảo API server đang chạy tại " +
          API_URL,
        timestamp: new Date(),
      };
      setMessages((prev) => [...prev, errorMessage]);
    } finally {
      setIsLoading(false);
    }
  };

  const hasMessages = messages.length > 0;

  const suggestions = [
    "Tôi bị đau đầu, buồn nôn và mờ mắt",
    "Đau họng kéo dài, nuốt không được",
    "Sốt cao, phát ban đỏ trên người",
    "Ho nhiều, khó thở về đêm",
  ];

  return (
    <div className="relative flex flex-col min-h-screen w-full bg-[#fcfcf9] dark:bg-[#202123] font-sans text-text-100 transition-colors duration-200">
      <AnimatePresence mode="wait">
        {!hasMessages ? (
          <motion.div
            key="welcome"
            className="flex-1 flex flex-col items-center justify-center px-4"
            variants={containerVariants}
            initial="hidden"
            animate="visible"
            exit={{ opacity: 0, y: -20, scale: 0.98, filter: "blur(4px)", transition: { duration: 0.35, ease: "easeInOut" } }}
          >
            <motion.div
              className="w-full max-w-3xl mb-8 sm:mb-10 text-center"
              variants={itemVariants}
            >
              <motion.div
                className="relative size-16 rounded-full bg-accent/20 flex items-center justify-center mx-auto mb-5"
                whileHover={{ scale: 1.1, rotate: 5 }}
                transition={{ type: "spring", stiffness: 400 }}
              >
                <Stethoscope className="size-8 text-accent" />
                <motion.div
                  className="absolute inset-0 rounded-full border-2 border-accent/30"
                  animate={{
                    scale: [1, 1.3, 1],
                    opacity: [0.6, 0, 0.6],
                  }}
                  transition={{
                    duration: 2.5,
                    repeat: Infinity,
                    ease: "easeInOut",
                  }}
                />
              </motion.div>

              <h1 className="text-3xl sm:text-4xl font-serif font-light text-text-200 mb-2 tracking-tight">
                <Typewriter
                  text="Chatbot Y tế GraphRAG"
                  speed={60}
                  showCursor={true}
                  cursorChar="_"
                  loop={false}
                  cursorClassName="ml-0.5 text-accent"
                />
              </h1>

              <motion.p
                className="text-base text-text-400 max-w-[500px] mx-auto mt-3"
                variants={itemVariants}
              >
                Hệ thống tư vấn y tế thông minh sử dụng PhoBERT, FAISS, Neo4j và Gemini AI.
              </motion.p>
            </motion.div>

            <motion.div
              className="flex gap-4 justify-center mb-8 flex-wrap max-w-[600px]"
              variants={containerVariants}
            >
              {featureItems.map((item) => (
                <motion.div
                  key={item.label}
                  className="flex items-center gap-2.5 px-4 py-2 rounded-xl bg-bg-200/60 dark:bg-bg-200/40 border border-bg-300/50 backdrop-blur-sm"
                  variants={itemVariants}
                  whileHover={{
                    scale: 1.05,
                    y: -2,
                    borderColor: "var(--accent)",
                    transition: { duration: 0.2 },
                  }}
                  whileTap={{ scale: 0.98 }}
                >
                  <item.icon className="size-4 text-accent" />
                  <div className="text-left">
                    <div className="text-xs font-semibold text-text-200">{item.label}</div>
                    <div className="text-[10px] text-text-400">{item.desc}</div>
                  </div>
                </motion.div>
              ))}
            </motion.div>

            <motion.div variants={itemVariants} className="w-full flex justify-center">
              <ClaudeChatInput onSendMessage={handleSend} />
            </motion.div>

            <div className="flex flex-wrap gap-2 justify-center max-w-[600px] mt-4">
              {suggestions.map((suggestion, i) => (
                <motion.button
                  key={suggestion}
                  custom={i}
                  variants={suggestionVariants}
                  initial="hidden"
                  animate="visible"
                  whileHover={{ scale: 1.05, y: -2 }}
                  whileTap={{ scale: 0.95 }}
                  onClick={() =>
                    handleSend({
                      message: suggestion,
                      files: [],
                      pastedContent: [],
                      model: "sonnet-4.5",
                      isThinkingEnabled: false,
                    })
                  }
                  className="px-3 py-1.5 rounded-full text-xs font-medium border border-bg-300 dark:border-bg-300/50 bg-transparent hover:bg-bg-200 text-text-300 hover:text-text-200 transition-colors duration-200"
                >
                  {suggestion}
                </motion.button>
              ))}
            </div>
          </motion.div>
        ) : (
          <motion.div
            key="chat"
            className="flex flex-col flex-1 h-screen"
            initial={{ opacity: 0, scale: 0.99 }}
            animate={{ opacity: 1, scale: 1 }}
            transition={{ duration: 0.35, ease: "easeOut" }}
          >
            <motion.header
              className="sticky top-0 z-20 flex items-center gap-3 px-4 sm:px-6 py-3 bg-[#fcfcf9]/80 dark:bg-[#202123]/80 backdrop-blur-lg border-b border-bg-300/50"
              initial={{ y: -20, opacity: 0 }}
              animate={{ y: 0, opacity: 1 }}
              transition={{ type: "spring", stiffness: 300, damping: 25 }}
            >
              <motion.div
                className="size-8 rounded-full bg-accent/20 flex items-center justify-center cursor-pointer"
                whileHover={{ rotate: 15, scale: 1.1 }}
                whileTap={{ scale: 0.95 }}
                transition={{ type: "spring", stiffness: 400, damping: 20 }}
              >
                <Stethoscope className="size-4 text-accent" />
              </motion.div>
              <div>
                <h2 className="text-sm font-semibold text-text-200">Chatbot Y tế GraphRAG</h2>
                <p className="text-[11px] text-text-400">PhoBERT + FAISS + Neo4j + Gemini AI</p>
              </div>
            </motion.header>

            <div className="flex-1 overflow-hidden">
              <ChatMessageList smooth className="px-4 sm:px-6 py-6">
                <div className="max-w-[720px] mx-auto">
                  <AnimatePresence mode="popLayout">
                    {messages.map((msg) => (
                      <MessageBubble
                        key={msg.id}
                        message={msg}
                        onStreamComplete={(id) =>
                          setMessages((prev) =>
                            prev.map((m) =>
                              m.id === id ? { ...m, isNew: false } : m
                            )
                          )
                        }
                      />
                    ))}
                    {isLoading && <LoadingIndicator key="loading" />}
                  </AnimatePresence>
                </div>
              </ChatMessageList>
            </div>

            <motion.div
              className="px-4 pb-4 pt-2 border-t border-bg-300/50 bg-[#fcfcf9]/60 dark:bg-[#202123]/60 backdrop-blur-lg"
              initial={{ y: 20, opacity: 0 }}
              animate={{ y: 0, opacity: 1 }}
              transition={{ delay: 0.2 }}
            >
              <ClaudeChatInput onSendMessage={handleSend} />
            </motion.div>
          </motion.div>
        )}
      </AnimatePresence>
    </div>
  );
}
