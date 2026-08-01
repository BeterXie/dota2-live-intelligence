import {
  Button,
  MessageBar,
  MessageBarActions,
  MessageBarBody,
  MessageBarTitle,
  Skeleton,
  SkeletonItem,
} from "@fluentui/react-components";
import { ArrowClockwise, Broadcast } from "@phosphor-icons/react";

export function MatchListLoading() {
  return (
    <div className="list-state loading-state" role="status" aria-label="正在读取实时比赛">
      <Skeleton aria-label="正在读取实时比赛">
        {[0, 1, 2].map((item) => (
          <div className="loading-row" key={item}>
            <SkeletonItem size={12} />
            <SkeletonItem size={24} />
            <SkeletonItem size={12} />
          </div>
        ))}
      </Skeleton>
    </div>
  );
}

export function MatchListEmpty({ onRefresh }: { onRefresh: () => void }) {
  return (
    <div className="list-state empty-state">
      <Broadcast aria-hidden size={36} weight="duotone" />
      <strong>当前没有实时比赛</strong>
      <p>采集器写入新的 live 比赛后，这里会显示可选择的比赛。</p>
      <Button icon={<ArrowClockwise />} onClick={onRefresh}>重新读取</Button>
    </div>
  );
}

export function MatchListError({ message, onRetry }: { message: string; onRetry: () => void }) {
  return (
    <MessageBar className="error-state" intent="error">
      <MessageBarBody>
        <MessageBarTitle>比赛列表读取失败</MessageBarTitle>
        {message}
      </MessageBarBody>
      <MessageBarActions>
        <Button appearance="transparent" icon={<ArrowClockwise />} onClick={onRetry}>重试</Button>
      </MessageBarActions>
    </MessageBar>
  );
}
