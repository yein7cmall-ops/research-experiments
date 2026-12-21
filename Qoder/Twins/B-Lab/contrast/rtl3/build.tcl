set here [file dirname [file normalize [info script]]]
foreach item {hh_latency.v trace_uart.v relation.v counter.v join.v lab.v} {add_design [file join $here $item]}
add_constraint [file join $here lab.fdc]
set_arch -family Logos2 -device PG2L200H -speedgrade -6 -package FBB484
compile -top_module lab
synthesize -ads -selected_syn_tool_opt 2
dev_map
pnr
report_timing
gen_bit_stream
puts "B_LAB_DONE"
