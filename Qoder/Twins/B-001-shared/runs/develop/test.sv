`timescale 1ns/1ps
// The environment is in this testbench only. Its hidden polarity does not connect
// to the DUT. A FEEDBACK page is assembled only after a complete decision reply.
module test;
reg clk=0,rst=1,start=0;always #5 clk=~clk;
reg [7:0] op;reg [255:0] payload;reg [6:0] idx;wire done;wire [47:0] word;
learn dut(clk,rst,start,op,payload,32'h0,1'b0,idx,done,word);
integer fd,out,truth,i,pages=0;reg executed;
initial begin
 fd=$fopen("commands.in","r");out=$fopen("sim.hex","w");if(!fd||!out)$fatal(1,"files");
 repeat(5)@(negedge clk);rst=0;
 while($fscanf(fd,"%h %h %d\n",op,payload,truth)==3)begin
  if(op==8'hd2) payload[0]=executed^truth[0];
  for(i=0;i<128;i=i+1)begin
   idx=i;start=1;@(negedge clk);start=0;while(!done)@(negedge clk);
   if(^word===1'bx || (i==0&&word[47:40]!==8'h53))$fatal(1,"bad page %0d word %0d: %h",pages,i,word);
   if(i==0 && op==8'hd1) executed=word[0];
   $fdisplay(out,"%012h",word);
  end
  pages=pages+1;
 end
 $fclose(out);$display("S01 PASS pages=%0d",pages);$finish;end
 initial #750000000 $fatal(1,"timeout");
endmodule
