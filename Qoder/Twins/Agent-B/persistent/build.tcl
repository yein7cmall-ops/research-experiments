set here [file dirname [file normalize [info script]]]
foreach item {hh_latency.v trace_uart.v page.v store.v twin_b.v} {add_design [file join $here $item]}
add_constraint [file join $here twin_b.fdc]
set_arch -family Logos2 -device PG2L200H -speedgrade -6 -package FBB484
compile -top_module twin_b
synthesize -ads -selected_syn_tool_opt 2
dev_map
pnr
report_timing
gen_bit_stream
puts "TWIN_B_COMPLETE"
