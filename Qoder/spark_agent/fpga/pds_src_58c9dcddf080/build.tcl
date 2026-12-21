set here [file dirname [file normalize [info script]]]
add_design [file join $here spark_top.v]
add_constraint [file join $here spark_top.fdc]
# Candidate from historical build; verify package and speed against the physical board before use.
set_arch -family Logos2 -device PG2L200H -speedgrade -7 -package FBB676
# PG2L200H rejects -top_module on synthesize, but accepts it during compile.
compile -top_module spark_top
synthesize -ads -selected_syn_tool_opt 2
dev_map
pnr
report_timing
gen_bit_stream
puts "SPARK_FLOW_FINISHED"
