"use client";
import * as DropdownMenuPrimitive from "@radix-ui/react-dropdown-menu";
import { cn } from "@/lib/utils";
export const DropdownMenu=DropdownMenuPrimitive.Root;
export const DropdownMenuTrigger=DropdownMenuPrimitive.Trigger;
export const DropdownMenuContent=DropdownMenuPrimitive.Content;
export const DropdownMenuItem=({className,...props}:React.ComponentProps<typeof DropdownMenuPrimitive.Item>)=><DropdownMenuPrimitive.Item className={cn("relative flex cursor-pointer select-none items-center rounded-md px-3 py-2 text-sm outline-none transition-colors focus:bg-paper data-[disabled]:pointer-events-none data-[disabled]:opacity-50",className)} {...props}/>;
