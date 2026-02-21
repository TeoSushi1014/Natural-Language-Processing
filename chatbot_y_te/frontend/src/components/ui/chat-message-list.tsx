import { useAutoScroll } from "@/components/hooks/use-auto-scroll";
import { cn } from "@/lib/utils";
import { ArrowDown } from "lucide-react";
import * as React from "react";

interface ChatMessageListProps extends React.HTMLAttributes<HTMLDivElement> {
  smooth?: boolean;
}

const ChatMessageList = React.forwardRef<HTMLDivElement, ChatMessageListProps>(
  ({ className, children, smooth = false, ...props }, _ref) => {
    const {
      scrollRef,
      isAtBottom,
      scrollToBottom,
      disableAutoScroll,
    } = useAutoScroll({
      smooth,
      content: children,
    });

    return (
      <div className="relative w-full h-full">
        <div
          className={cn(
            "flex flex-col w-full h-full p-4 overflow-y-auto custom-scrollbar",
            className
          )}
          ref={scrollRef}
          onWheel={disableAutoScroll}
          onTouchMove={disableAutoScroll}
          {...props}
        >
          <div className="flex flex-col gap-6">{children}</div>
        </div>

        {!isAtBottom && (
          <button
            onClick={() => {
              scrollToBottom();
            }}
            className="absolute bottom-2 left-1/2 transform -translate-x-1/2 inline-flex items-center justify-center h-8 w-8 rounded-full border border-bg-300 bg-bg-100 shadow-md hover:bg-bg-200 transition-all duration-150 ease-out z-10"
            aria-label="Scroll to bottom"
          >
            <ArrowDown className="h-4 w-4 text-text-300" />
          </button>
        )}
      </div>
    );
  }
);

ChatMessageList.displayName = "ChatMessageList";

export { ChatMessageList };
