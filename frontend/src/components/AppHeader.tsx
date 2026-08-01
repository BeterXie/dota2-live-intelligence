import { Tab, TabList } from "@fluentui/react-components";
import { Crosshair, Database } from "@phosphor-icons/react";

export function AppHeader() {
  return (
    <header className="app-header">
      <div className="brand-lockup">
        <span className="brand-mark"><Crosshair aria-hidden size={22} weight="duotone" /></span>
        <span>
          <strong>Live Intelligence</strong>
          <small>Dota 2 实时决策上下文</small>
        </span>
      </div>
      <nav aria-label="主导航">
        <TabList selectedValue="live" size="small">
          <Tab value="live">实时比赛</Tab>
          <Tab value="prematch" disabled>赛前比赛</Tab>
          <Tab value="replay" disabled>赛后复盘</Tab>
          <Tab value="strategy" disabled>策略记录</Tab>
          <Tab value="health" disabled>系统状态</Tab>
        </TabList>
      </nav>
      <div className="source-lockup" title="外部观测先持久化，再由 API 提供">
        <Database aria-hidden size={17} weight="duotone" />
        <span>PostgreSQL</span>
      </div>
    </header>
  );
}
