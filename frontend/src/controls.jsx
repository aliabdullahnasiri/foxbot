import React from "react";
import * as Select from "@radix-ui/react-select";
import { Button, Input, Label, SearchField } from "react-aria-components";
import { Check, ChevronDown, Search, X } from "lucide-react";
import { flexRender } from "@tanstack/react-table";

export function RuleSearch({ value, onChange }) {
  return (
    <SearchField
      className="ruleSearch"
      value={value}
      onChange={onChange}
      aria-label="Search rules"
    >
      <Label className="fieldLabel">Search rules</Label>
      <div className="searchBox">
        <Search size={16} aria-hidden="true" />
        <Input placeholder="Name or indicator" />
        <Button className="clearField" aria-label="Clear rule search">
          <X size={14} />
        </Button>
      </div>
    </SearchField>
  );
}

export function Dropdown({ label, value, onChange, options, tone = "light" }) {
  return (
    <Select.Root value={value} onValueChange={onChange}>
      <Select.Trigger
        className="dropdownTrigger"
        data-tone={tone}
        aria-label={label}
      >
        <Select.Value />
        <Select.Icon asChild>
          <ChevronDown size={15} />
        </Select.Icon>
      </Select.Trigger>
      <Select.Portal>
        <Select.Content
          position="popper"
          sideOffset={5}
          collisionPadding={8}
          align="end"
          className="dropdownMenu"
          data-tone={tone}
        >
          <Select.Viewport>
            {options.map(([key, text]) => (
              <Select.Item className="dropdownOption" value={key} key={key}>
                <Select.ItemText>{text}</Select.ItemText>
                <Select.ItemIndicator>
                  <Check size={15} />
                </Select.ItemIndicator>
              </Select.Item>
            ))}
          </Select.Viewport>
        </Select.Content>
      </Select.Portal>
    </Select.Root>
  );
}

export function DataTable({ table, label }) {
  return (
    <div className="tableScroll" role="region" tabIndex={0} aria-label={label}>
      <table aria-label={label}>
        <thead>
          {table.getHeaderGroups().map((group) => (
            <tr key={group.id}>
              {group.headers.map((header) => (
                <th scope="col" key={header.id}>
                  {flexRender(
                    header.column.columnDef.header,
                    header.getContext(),
                  )}
                </th>
              ))}
            </tr>
          ))}
        </thead>
        <tbody>
          {table.getRowModel().rows.map((row) => (
            <tr key={row.id}>
              {row.getVisibleCells().map((cell, index) => {
                const Tag = index === 0 ? "th" : "td";
                return (
                  <Tag key={cell.id} scope={index === 0 ? "row" : undefined}>
                    {flexRender(cell.column.columnDef.cell, cell.getContext())}
                  </Tag>
                );
              })}
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}
